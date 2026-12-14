import unittest

from codex_threadctl import formatting


class FormattingTests(unittest.TestCase):
    def test_inspection_labels_independent_state_surfaces(self):
        inspection = {
            "thread": {
                "id": "thread",
                "loaded": True,
                "status": {"type": "active", "activeFlags": ["waiting"]},
                "cwd": "/work",
            },
            "context": {
                "usedTokens": 50_000,
                "windowTokens": 200_000,
                "percentLeft": 80,
                "observedAt": 1,
                "observedAgoSeconds": 4,
            },
            "compaction": {"windowNumber": 2, "lastAt": 1, "lastAgoSeconds": 5},
            "goal": {
                "status": "active",
                "objective": "review",
                "tokensUsed": 100,
                "tokenBudget": 1000,
                "timeUsedSeconds": 3,
            },
            "goalError": None,
            "latestTurn": {
                "id": "turn",
                "status": "inProgress",
                "itemsView": "full",
                "startedAt": 1,
                "completedAt": None,
                "startedAgoSeconds": 5,
                "completedAgoSeconds": None,
                "durationMs": None,
                "error": None,
                "items": [
                    {
                        "type": "commandExecution",
                        "status": "completed",
                        "command": "make test",
                        "cwd": "/work",
                        "exitCode": 0,
                        "durationMs": 0,
                    }
                ],
            },
            "previousTurn": None,
        }
        output = formatting.format_inspection(inspection)
        self.assertIn("thread\tloaded\tactive\tthread", output)
        self.assertIn("context\tused=50000\twindow=200000\tleft=80%", output)
        self.assertIn("goal\tactive\ttokens=100\tbudget=1000\ttime=3s", output)
        self.assertIn('commandExecution:completed\t"make test"\tduration=<1ms\texit=0', output)
        inspection["goal"]["tokenBudget"] = None
        self.assertIn("budget=unbounded", formatting.format_inspection(inspection))

    def test_brief_inspection_keeps_locators_and_leaves_exact_text_available(self):
        text = "first line\n" + ("large response " * 1000) + "last line"
        inspection = {
            "thread": {"id": "worker", "loaded": True},
            "goal": {"status": "active", "objective": text},
            "latestTurn": {
                "id": "turn", "status": "completed", "error": {"message": text},
                "items": [{"type": "agentMessage", "id": "reply", "text": text}],
            },
        }
        brief = formatting.format_inspection(inspection, brief=True)
        self.assertLess(len(brief), 1200)
        self.assertEqual(brief.count("\ttruncated"), 3)
        self.assertIn("item=reply", brief)
        self.assertIn("turn", brief)
        self.assertNotIn("last line", brief)
        self.assertIn("last line", formatting.format_inspection(inspection))
        self.assertEqual(inspection["latestTurn"]["items"][0]["text"], text)

    def test_message_preview_is_single_line_and_bounded(self):
        preview = formatting.message_preview("first\n" + "x" * 200)
        self.assertNotIn("\n", preview)
        self.assertEqual(len(preview), 160)
        self.assertTrue(preview.endswith("..."))

    def test_items_print_composite_locator_first(self):
        output = formatting.format_items(
            [
                {
                    "turnId": "turn",
                    "itemId": "item",
                    "type": "contextCompaction",
                    "turnStatus": "completed",
                }
            ]
        )
        self.assertEqual(output, "turn\titem\tcontextCompaction")

    def test_thread_list_is_id_first_and_labels_server_state(self):
        output = formatting.format_thread_list(
            [
                {
                    "id": "child",
                    "status": {"type": "active", "activeFlags": ["waiting"]},
                    "recencyAt": 2,
                    "updatedAt": 3,
                    "createdAt": 1,
                    "parentThreadId": "parent",
                    "agentNickname": "Ada",
                    "agentRole": "explorer",
                    "agentPath": "/root/reviewer",
                    "cwd": "/work",
                    "preview": "first\nsecond",
                }
            ]
        )
        self.assertTrue(output.startswith("child\tserver=active\t"))
        self.assertIn("updated=1970-01-01T00:00:03Z", output)
        self.assertIn("flags=waiting", output)
        self.assertIn('parent="parent"', output)
        self.assertIn('nickname="Ada"', output)
        self.assertIn('task-name="/root/reviewer"', output)
        self.assertIn('preview="first second"', output)
