from __future__ import annotations

import argparse
import contextlib
import io
import unittest
from unittest import mock

from codex_goalctl import __version__, appserver, cli


class ParseTests(unittest.TestCase):
    def test_invalid_environment_timeout_is_a_usage_error(self) -> None:
        with mock.patch.dict("os.environ", {"CODEX_GOALCTL_TIMEOUT": "nan"}):
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit):
                    cli.main(["get", "thread"])
        self.assertIn("--timeout", stderr.getvalue())

    def test_out_of_range_budget_fails_before_connecting_or_clearing(self) -> None:
        with mock.patch.object(cli, "connect_appserver") as connect:
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit):
                    cli.main(["replace", "thread", "work", "--token-budget", str(2**63)])
            connect.assert_not_called()
        self.assertIn("64-bit", stderr.getvalue())

    def test_timeout_must_be_positive(self) -> None:
        self.assertEqual(cli.positive_float("1.5"), 1.5)
        for value in ("0", "nan", "inf", "-inf"):
            with self.subTest(value=value):
                with self.assertRaises(argparse.ArgumentTypeError):
                    cli.positive_float(value)

    def test_parser_rejects_negative_timeout(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                cli.build_parser().parse_args(["--timeout", "-1", "get", "thread"])

    def test_token_budget_update_options_are_mutually_exclusive(self) -> None:
        args = cli.build_parser().parse_args(
            ["update", "thread", "--clear-token-budget"]
        )
        self.assertTrue(args.clear_token_budget)

        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                cli.build_parser().parse_args(
                    [
                        "update",
                        "thread",
                        "--token-budget",
                        "1000",
                        "--clear-token-budget",
                    ]
                )

    def test_common_options_work_after_subcommand_arguments(self) -> None:
        args = cli.build_parser().parse_args(
            ["replace", "thread", "objective", "--json", "--timeout", "5"]
        )
        self.assertTrue(args.json)
        self.assertEqual(args.timeout, 5)

    def test_version(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaisesRegex(SystemExit, "0"):
                cli.build_parser().parse_args(["--version"])
        self.assertEqual(output.getvalue(), f"codex-goalctl {__version__}\n")

    def test_endpoint_option_and_environment(self) -> None:
        with mock.patch.dict("os.environ", {"CODEX_GOALCTL_ENDPOINT": "unix://"}):
            parser = cli.build_parser()
            self.assertIsNone(parser.parse_args(["get", "thread"]).endpoint)
            for arguments in (
                ["--endpoint", "ws://localhost:1", "get", "thread"],
                ["get", "thread", "--endpoint", "ws://localhost:1"],
            ):
                self.assertEqual(parser.parse_args(arguments).endpoint, "ws://localhost:1")

    def test_standalone_before_and_after_subcommand(self):
        for arguments in (["--standalone", "get", "thread"], ["get", "thread", "--standalone"]):
            self.assertTrue(cli.build_parser().parse_args(arguments).standalone)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                cli.build_parser().parse_args(["get", "thread", "--standalone", "--endpoint", "unix://"])


class FakeApp:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.closed = False

    def request(self, method: str, params: dict) -> dict:
        self.calls.append((method, params))
        if method == "thread/goal/clear":
            return {"cleared": True}
        if method == "thread/goal/set":
            goal = {
                "objective": params.get("objective", "existing objective"),
                "status": params.get("status", "active"),
            }
            if "tokenBudget" in params:
                goal["tokenBudget"] = params["tokenBudget"]
            return {"goal": goal}
        raise AssertionError(f"unexpected method: {method}")

    def close(self) -> None:
        self.closed = True


class GoalCommandTests(unittest.TestCase):
    def test_replace_reconciles_the_failed_step_without_repeating_mutations(self) -> None:
        for responses, expected in [
            ([{}], "clear unconfirmed, replacement not sent"),
            ([{"cleared": "true"}], "clear unconfirmed, replacement not sent"),
            ([{"cleared": False}, cli.GoalctlError("timeout")], "no previous goal"),
            ([{"cleared": True}, BrokenPipeError("closed")], "previous goal cleared"),
            ([{"cleared": True}, {"goal": None}], "previous goal cleared"),
        ]:
            with self.subTest(responses=responses):
                app = FakeApp()
                app.request = mock.Mock(side_effect=responses)
                with mock.patch.object(cli, "connect_appserver", return_value=app):
                    with contextlib.redirect_stderr(io.StringIO()) as stderr:
                        self.assertEqual(cli.main(["replace", "thread", "fresh", "--json"]), 1)
                self.assertIn(expected, stderr.getvalue())
                self.assertIn("get thread --json", stderr.getvalue())
                self.assertEqual(app.request.call_count, len(responses))
                self.assertTrue(app.closed)

    def test_missing_goal_field_is_distinct_from_no_goal(self) -> None:
        with mock.patch.object(cli, "appserver_request", side_effect=[{}, {"goal": None}]):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["get", "thread", "--json"]), 1)
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(cli.main(["get", "thread", "--json"]), 0)
                self.assertIn('"goal": null', stdout.getvalue())

    def test_parent_owned_goal_write_has_actionable_error(self) -> None:
        app = object.__new__(appserver.AppServer)
        app.next_id = 1
        app.send = mock.Mock()
        app.wait_for = mock.Mock(
            side_effect=cli.GoalctlError(
                "direct app-server input is not allowed for multi-agent v2 sub-agents"
            )
        )

        with self.assertRaisesRegex(
            cli.GoalctlError,
            "native parent",
        ):
            app.request("thread/goal/set", {"threadId": "child"})

        with self.assertRaisesRegex(cli.GoalctlError, "direct app-server input"):
            app.request("thread/goal/get", {"threadId": "child"})

    def test_replace_clears_before_setting_fresh_active_goal(self) -> None:
        app = FakeApp()
        args = argparse.Namespace(
            thread_id="00000000-0000-4000-8000-000000000001",
            objective="new objective",
            status=None,
            token_budget=1000,
            clear_token_budget=False,
            json=False,
        )

        with mock.patch.object(cli, "connect_appserver", return_value=app):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = cli.cmd_replace(args)

        self.assertEqual(rc, 0)
        self.assertEqual(
            app.calls,
            [
                (
                    "thread/goal/clear",
                    {"threadId": "00000000-0000-4000-8000-000000000001"},
                ),
                (
                    "thread/goal/set",
                    {
                        "threadId": "00000000-0000-4000-8000-000000000001",
                        "objective": "new objective",
                        "status": "active",
                        "tokenBudget": 1000,
                    },
                ),
            ],
        )
        self.assertTrue(app.closed)
        self.assertEqual(stdout.getvalue(), "active\tnew objective\n")

    def test_update_only_sends_supplied_goal_fields(self) -> None:
        app = FakeApp()
        args = argparse.Namespace(
            thread_id="00000000-0000-4000-8000-000000000001",
            objective=None,
            status="paused",
            token_budget=None,
            clear_token_budget=False,
            json=False,
        )

        with mock.patch.object(cli, "connect_appserver", return_value=app):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = cli.cmd_update(args)

        self.assertEqual(rc, 0)
        self.assertEqual(
            app.calls,
            [
                (
                    "thread/goal/set",
                    {
                        "threadId": "00000000-0000-4000-8000-000000000001",
                        "status": "paused",
                    },
                )
            ],
        )
        self.assertTrue(app.closed)
        self.assertEqual(stdout.getvalue(), "paused\texisting objective\n")

    def test_update_rejects_noop_before_connecting_appserver(self) -> None:
        args = argparse.Namespace(
            objective=None,
            status=None,
            token_budget=None,
            clear_token_budget=False,
        )

        with mock.patch.object(cli, "connect_appserver") as connect:
            with self.assertRaises(cli.GoalctlError):
                cli.cmd_update(args)

        connect.assert_not_called()

    def test_update_can_clear_token_budget(self) -> None:
        app = FakeApp()
        args = argparse.Namespace(
            thread_id="00000000-0000-4000-8000-000000000001",
            objective=None,
            status=None,
            token_budget=None,
            clear_token_budget=True,
            json=False,
        )

        with mock.patch.object(cli, "connect_appserver", return_value=app):
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli.cmd_update(args)

        self.assertEqual(rc, 0)
        self.assertEqual(
            app.calls,
            [
                (
                    "thread/goal/set",
                    {
                        "threadId": "00000000-0000-4000-8000-000000000001",
                        "tokenBudget": None,
                    },
                )
            ],
        )

    def test_clear_prints_json_result(self) -> None:
        args = argparse.Namespace(
            thread_id="00000000-0000-4000-8000-000000000001",
            json=True,
        )

        with mock.patch.object(
            cli,
            "appserver_request",
            return_value={"cleared": True},
        ) as request:
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                rc = cli.cmd_clear(args)

        self.assertEqual(rc, 0)
        request.assert_called_once_with(
            args,
            "thread/goal/clear",
            {"threadId": "00000000-0000-4000-8000-000000000001"},
        )
        self.assertIn('"cleared": true', stdout.getvalue())

    def test_get_rejects_invalid_result(self) -> None:
        args = argparse.Namespace(
            thread_id="00000000-0000-4000-8000-000000000001",
            json=False,
        )

        with mock.patch.object(cli, "appserver_request", return_value=[]):
            with self.assertRaisesRegex(cli.GoalctlError, "invalid thread/goal/get"):
                cli.cmd_get(args)


if __name__ == "__main__":
    unittest.main()
