from __future__ import annotations

import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codex_wakectl import commands
from codex_wakectl import conditions
from codex_wakectl import parser
from codex_wakectl.actions import input_action
from codex_wakectl.actions import event_action
from codex_threadctl.errors import (
    DeliveryUncertain,
    DirectInputUnsupported,
    NotificationUncertain,
    ThreadStateError,
)
from codex_wakectl.conditions import new_job
from codex_wakectl.errors import EventDeliveryUncertain
from codex_wakectl.state import insert_job
from codex_wakectl.state import list_jobs


class FakeAppServer:
    def __init__(self, endpoint: str, timeout: float, **kwargs: object) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    async def __aenter__(self) -> "FakeAppServer":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


def runner_args(state: Path) -> argparse.Namespace:
    return argparse.Namespace(
        state=state,
        lease_seconds=300,
        limit=None,
        endpoint="unix://",
        timeout=1.0,
        json=True,
    )


class RunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_first_ready_goal_stays_bound_when_delivery_is_deferred(self) -> None:
        for exc in (ThreadStateError("active"), OSError("offline")):
            with self.subTest(error=exc), tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp) / "jobs.sqlite3"
                job = new_job(
                    {"type": "goal", "threadId": "worker", "tokensUsedEvery": 10},
                    "main", event_action(), "unix://",
                )
                insert_job(state, job)
                goal = {"createdAt": 1, "tokensUsed": 25}
                with (
                    mock.patch.object(commands, "AppServer", FakeAppServer),
                    mock.patch.object(conditions, "get_goal", mock.AsyncMock(return_value=goal)),
                    mock.patch.object(commands, "deliver_action", side_effect=exc) as deliver,
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(await commands.cmd_run(runner_args(state)), int(isinstance(exc, OSError)))
                    pending = list_jobs(state)[0]
                    self.assertEqual(pending["condition"]["goalCreatedAt"], 1)
                    self.assertEqual(pending["lastTokensUsedBucket"], 0)
                    goal["createdAt"] = 2
                    self.assertEqual(await commands.cmd_run(runner_args(state)), 0)
                self.assertEqual(list_jobs(state, include_all=True)[0]["status"], "superseded")
                deliver.assert_awaited_once()

    async def test_unconfirmed_event_never_reports_pending_or_retries(self) -> None:
        for exc in (EventDeliveryUncertain("item"), NotificationUncertain("item")):
            with self.subTest(error=exc), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "jobs.sqlite3"
                job = new_job({"type": "time", "at": 1}, "main", event_action(), "unix://")
                insert_job(path, job)
                args = runner_args(path)
                args.json = False
                with (
                    mock.patch.object(commands, "AppServer", FakeAppServer),
                    mock.patch.object(commands, "deliver_action", side_effect=exc) as deliver,
                    contextlib.redirect_stderr(io.StringIO()) as output,
                ):
                    self.assertEqual(await commands.cmd_run(args), 1)
                    self.assertEqual(await commands.cmd_run(args), 0)
                self.assertTrue(output.getvalue().startswith("uncertain\t" + job["id"]))
                self.assertEqual(list_jobs(path)[0]["lastEventItemId"], "item")
                deliver.assert_awaited_once()

    async def test_failed_condition_is_visible_to_runner_and_observer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.sqlite3"
            job = new_job({"type": "time", "at": 1}, "main", event_action(), "unix://")
            insert_job(path, job)
            with (
                mock.patch.object(commands, "condition_ready", mock.AsyncMock(
                    return_value=(False, {"status": "failed"}, "missing turn")
                )),
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(await commands.cmd_run(runner_args(path)), 1)
            self.assertEqual(json.loads(output.getvalue())["skipped"][0]["status"], "failed")
            self.assertEqual(list_jobs(path)[0]["status"], "failed")

    async def test_goal_watch_can_precede_assignment_and_observe_first_terminal_goal(self) -> None:
        goal = None

        async def get_goal(app, thread_id):
            self.assertEqual(thread_id, "worker")
            return goal

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            args = parser.build_parser().parse_args([
                "add", "goal", "worker", "--status", "complete", "--to", "main",
                "--state", str(state),
            ])
            with (
                mock.patch.object(commands, "AppServer", FakeAppServer),
                mock.patch.object(commands, "get_goal", get_goal),
                mock.patch.object(conditions, "get_goal", get_goal),
                mock.patch.object(commands, "deliver_action", mock.AsyncMock(return_value={
                    "itemId": "event", "turnId": "main-turn", "delivery": "eventStarted",
                })) as deliver,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_add(args), 0)
                self.assertNotIn("goalCreatedAt", list_jobs(state)[0]["condition"])
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0)
                self.assertEqual(list_jobs(state)[0]["status"], "pending")
                deliver.assert_not_awaited()

                # The worker may finish before the runner's first goal observation.
                goal = {"status": "complete", "tokensUsed": 85, "createdAt": 10}
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0)
                deliver.assert_awaited_once()

            stored = list_jobs(state, include_all=True)[0]
            self.assertEqual(stored["condition"]["goalCreatedAt"], 10)
            self.assertEqual(stored["status"], "fired")
            self.assertEqual(stored["fireCount"], 1)

    async def test_event_delivery_records_agent_item_and_empty_turn(self) -> None:
        async def ready(*args: object, **kwargs: object):
            return True, {}, "scheduled time reached"

        async def deliver(*args: object, **kwargs: object):
            return {
                "itemId": "amsg_wake_job_1",
                "turnId": "wake-turn",
                "delivery": "eventStarted",
            }

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            insert_job(
                state,
                new_job(
                    {"type": "time", "at": 1},
                    "target",
                    event_action(),
                    "unix:///tmp/codex.sock",
                ),
            )
            with (
                mock.patch.object(commands, "AppServer", FakeAppServer),
                mock.patch.object(commands, "condition_ready", ready),
                mock.patch.object(commands, "deliver_action", deliver),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0)

            stored = list_jobs(state, include_all=True)[0]
            self.assertEqual(stored["status"], "fired")
            self.assertEqual(stored["lastEventItemId"], "amsg_wake_job_1")
            self.assertEqual(stored["lastTurnId"], "wake-turn")
            self.assertEqual(stored["lastDeliveryMode"], "eventStarted")

    async def test_goal_job_is_superseded_by_replacement(self) -> None:
        goal = {
            "status": "active",
            "tokensUsed": 5250,
            "createdAt": 20,
        }

        async def get_goal(app: object, thread_id: str):
            return dict(goal)

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            job = new_job(
                {
                    "type": "goal",
                    "threadId": "worker",
                    "tokensUsedEvery": 1000,
                    "goalCreatedAt": 10,
                },
                "main",
                input_action("milestone"),
                "unix:///tmp/codex.sock",
            )
            job["lastTokensUsedBucket"] = 4
            insert_job(state, job)

            with (
                mock.patch.object(commands, "AppServer", FakeAppServer),
                mock.patch.object(conditions, "get_goal", get_goal),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0)
            stored = list_jobs(state, include_all=True)[0]
            self.assertEqual(stored["status"], "superseded")
            self.assertEqual(stored["fireCount"], 0)

    async def test_stop_job_persists_turn_cursor_then_fires_on_completion(self) -> None:
        turns = [
            {"id": "turn-2", "status": "inProgress"},
            {"id": "turn-1", "status": "completed"},
        ]
        sent: list[tuple[str, str]] = []

        async def list_turn_page(
            app: object,
            thread_id: str,
            *,
            cursor: str | None = None,
            limit: int = 50,
            sort_direction: str = "desc",
            items_view: str = "notLoaded",
        ) -> dict[str, object]:
            return {"data": [dict(turn) for turn in turns], "nextCursor": None}

        async def deliver_action(
            app: object,
            job: dict[str, object],
            reason: str,
        ) -> dict[str, str]:
            action = job["action"]
            assert isinstance(action, dict)
            sent.append((str(job["targetThreadId"]), str(action["message"])))
            return {
                "turnId": "wake-turn",
                "clientMessageId": "client",
                "delivery": "started",
            }

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            job = new_job(
                {
                    "type": "stop",
                    "threadId": "worker",
                    "cursorTurnId": "turn-1",
                    "cursorTurnStatus": "completed",
                },
                "main",
                input_action("worker stopped"),
                "unix:///tmp/codex.sock",
            )
            insert_job(state, job)

            with (
                mock.patch.object(commands, "AppServer", FakeAppServer),
                mock.patch.object(conditions, "list_turn_page", list_turn_page),
                mock.patch.object(commands, "deliver_action", deliver_action),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0)
                pending = list_jobs(state, include_all=True)[0]
                self.assertEqual(pending["condition"]["cursorTurnId"], "turn-2")
                self.assertEqual(pending["condition"]["cursorTurnStatus"], "inProgress")

                turns[0]["status"] = "completed"
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0)

            fired = list_jobs(state, include_all=True)[0]
            self.assertEqual(fired["status"], "fired")
            self.assertEqual(fired["fireCount"], 1)
            self.assertEqual(fired["lastDeliveryMode"], "started")
            self.assertEqual(fired["lastClientMessageId"], "client")
            self.assertEqual(sent, [("main", "worker stopped")])

    async def test_exact_stop_job_survives_inconsistent_startup_history(self) -> None:
        pages = iter([
            {"data": []},
            {"data": [{"id": "turn-1", "status": "inProgress"}]},
            {"data": []},
            {"data": []},
            {"data": [{"id": "turn-1", "status": "interrupted", "completedAt": None}]},
            {"data": [{"id": "turn-1", "status": "inProgress"}]},
            {"data": [
                {"id": "turn-2", "status": "inProgress"},
                {"id": "turn-1", "status": "completed", "completedAt": 100},
            ]},
        ])
        statuses = iter(["idle", "active", "idle"])

        class StartupApp(FakeAppServer):
            async def request(self, method, params):
                if method == "thread/turns/list":
                    return next(pages)
                if method == "thread/read":
                    return {"thread": {"status": {"type": next(statuses)}}}
                raise AssertionError(method)

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            args = parser.build_parser().parse_args([
                "add", "stop", "worker", "--turn", "turn-1", "--to", "main",
                "--state", str(state),
            ])
            with (
                mock.patch.object(commands, "AppServer", StartupApp),
                mock.patch.object(commands, "deliver_action", return_value={
                    "itemId": "event", "turnId": "wake-turn", "delivery": "eventStarted",
                }) as deliver,
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(await commands.cmd_add(args), 0)
                for _ in range(2):
                    self.assertEqual(await commands.cmd_run(runner_args(state)), 0, output.getvalue())
                    self.assertEqual(list_jobs(state, include_all=True)[0]["status"], "pending")
                deliver.assert_not_awaited()
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0, output.getvalue())
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0)
                deliver.assert_awaited_once()

            job = list_jobs(state, include_all=True)[0]
            self.assertEqual(job["status"], "fired")
            self.assertEqual(job["fireCount"], 1)

    async def test_exact_stop_job_fires_for_already_completed_turn(self) -> None:
        async def list_turn_page(
            app: object,
            thread_id: str,
            *,
            cursor: str | None = None,
            limit: int = 50,
            sort_direction: str = "desc",
            items_view: str = "notLoaded",
        ) -> dict[str, object]:
            return {
                "data": [{"id": "turn-1", "status": "completed"}],
                "nextCursor": None,
            }

        async def deliver_action(
            app: object,
            job: dict[str, object],
            reason: str,
        ) -> dict[str, str]:
            return {
                "turnId": "wake-turn",
                "clientMessageId": "client",
                "delivery": "started",
            }

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            insert_job(
                state,
                new_job(
                    {"type": "stop", "threadId": "worker", "turnId": "turn-1"},
                    "main",
                    input_action("worker stopped"),
                    "unix:///tmp/codex.sock",
                ),
            )

            with (
                mock.patch.object(commands, "AppServer", FakeAppServer),
                mock.patch.object(conditions, "list_turn_page", list_turn_page),
                mock.patch.object(commands, "deliver_action", deliver_action),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0)

            fired = list_jobs(state, include_all=True)[0]
            self.assertEqual(fired["status"], "fired")
            self.assertEqual(fired["lastReason"], "turn turn-1 completed")

    async def test_deferred_delivery_stays_pending_without_runner_failure(self) -> None:
        async def ready(*args: object, **kwargs: object):
            return True, {}, "ready"

        async def defer(*args: object, **kwargs: object):
            raise ThreadStateError("thread is active")

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            job = new_job(
                {"type": "time", "at": 1},
                "target",
                input_action("message"),
                "unix:///tmp/codex.sock",
            )
            insert_job(state, job)

            with (
                mock.patch.object(commands, "AppServer", FakeAppServer),
                mock.patch.object(commands, "condition_ready", ready),
                mock.patch.object(commands, "deliver_action", defer),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_run(runner_args(state)), 0)

            pending = list_jobs(state, include_all=True)[0]
            self.assertEqual(pending["status"], "pending")
            self.assertEqual(pending["lastReason"], "thread is active")
            self.assertNotIn("lastError", pending)

    async def test_parent_owned_delivery_fails_permanently(self) -> None:
        async def ready(*args: object, **kwargs: object):
            return True, {}, "ready"

        async def reject(*args: object, **kwargs: object):
            raise DirectInputUnsupported("thread is controlled by its native parent")

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            insert_job(
                state,
                new_job(
                    {"type": "time", "at": 1},
                    "v2-child",
                    input_action("message"),
                    "unix:///tmp/codex.sock",
                ),
            )

            with (
                mock.patch.object(commands, "AppServer", FakeAppServer),
                mock.patch.object(commands, "condition_ready", ready),
                mock.patch.object(commands, "deliver_action", reject),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_run(runner_args(state)), 1)

            stored = list_jobs(state, include_all=True)[0]
            self.assertEqual(stored["status"], "failed")
            self.assertEqual(
                stored["lastError"],
                "thread is controlled by its native parent",
            )

    async def test_operational_error_makes_runner_fail_and_remains_visible(self) -> None:
        class BrokenAppServer(FakeAppServer):
            async def __aenter__(self) -> "BrokenAppServer":
                raise OSError("socket unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            job = new_job(
                {
                    "type": "stop",
                    "threadId": "worker",
                    "cursorTurnId": None,
                    "cursorTurnStatus": None,
                },
                "main",
                input_action("message"),
                "unix:///tmp/codex.sock",
            )
            insert_job(state, job)

            with (
                mock.patch.object(commands, "AppServer", BrokenAppServer),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_run(runner_args(state)), 1)

            pending = list_jobs(state, include_all=True)[0]
            self.assertEqual(pending["status"], "pending")
            self.assertEqual(pending["lastError"], "socket unavailable")

    async def test_missing_turn_result_is_recorded_as_operational_error(self) -> None:
        async def ready(*args: object, **kwargs: object):
            return True, {}, "ready"

        async def missing_delivery(*args: object, **kwargs: object):
            return None

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            insert_job(
                state,
                new_job(
                    {"type": "time", "at": 1},
                    "target",
                    input_action("message"),
                    "unix:///tmp/codex.sock",
                ),
            )
            with (
                mock.patch.object(commands, "AppServer", FakeAppServer),
                mock.patch.object(commands, "condition_ready", ready),
                mock.patch.object(commands, "deliver_action", missing_delivery),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_run(runner_args(state)), 1)

            pending = list_jobs(state, include_all=True)[0]
            self.assertEqual(pending["status"], "pending")
            self.assertEqual(
                pending["lastError"],
                "condition was ready but input was not delivered",
            )

    async def test_uncertain_delivery_is_not_retried(self) -> None:
        async def ready(*args: object, **kwargs: object):
            return True, {}, "ready"

        async def uncertain(*args: object, **kwargs: object):
            raise DeliveryUncertain("submission", "client")

        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            insert_job(
                state,
                new_job(
                    {"type": "time", "at": 1},
                    "target",
                    input_action("message"),
                    "unix:///tmp/codex.sock",
                ),
            )
            with (
                mock.patch.object(commands, "AppServer", FakeAppServer),
                mock.patch.object(commands, "condition_ready", ready),
                mock.patch.object(commands, "deliver_action", uncertain),
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(await commands.cmd_run(runner_args(state)), 1)

            self.assertEqual(json.loads(output.getvalue())["skipped"][0]["status"], "uncertain")
            stored = list_jobs(state, include_all=True)[0]
            self.assertEqual(stored["status"], "uncertain")
            self.assertEqual(stored["lastTurnId"], "submission")
            self.assertEqual(stored["lastClientMessageId"], "client")

    async def test_runner_rechecks_lease_before_delivery(self) -> None:
        async def ready(*args: object, **kwargs: object):
            return True, {}, "ready"

        delivery = mock.AsyncMock()
        args = runner_args(Path("unused"))
        args.lease_seconds = 1
        args.timeout = 2.0
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "jobs.sqlite3"
            args.state = state
            insert_job(
                state,
                new_job(
                    {"type": "time", "at": 1},
                    "target",
                    input_action("message"),
                    "unix:///tmp/codex.sock",
                ),
            )
            with (
                mock.patch.object(commands, "condition_ready", ready),
                mock.patch.object(
                    commands,
                    "renew_claimed_job",
                    side_effect=[True, False],
                ) as renew,
                mock.patch.object(commands, "deliver_action", delivery),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(await commands.cmd_run(args), 1)

        delivery.assert_not_awaited()
        self.assertEqual(renew.call_args_list[0].args[3], 25)


if __name__ == "__main__":
    unittest.main()
