import io
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path

from smartfarm import COMMAND_LEASE, Controller, read_json, write_json
from smartfarm_config import FARM_SCHEMA
from smartfarm_telegram import Decision, Telegram


class SmartFarmTest(unittest.TestCase):
    now = 1_800_000_000

    def setUp(self):
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        self.directory = Path(contexts.enter_context(tempfile.TemporaryDirectory()))
        contexts.enter_context(redirect_stdout(io.StringIO()))
        self.config_path = self.directory / "params.json"
        self.config = {name: value["default"] for name, value in FARM_SCHEMA.items()}
        self.config.update(Farm_Mode=2, Mist_Enabled=1, Sensor_Max_Age=5, Approval_Timeout=10)
        write_json(self.config_path, self.config)
        self.farm = Controller(self.directory, self.config_path, publish=True)
        self.replies = []

    def sample(self, elapsed=0, **changes):
        sample = {
            "sampled_at": self.now + elapsed,
            "temperature": 28,
            "humidity": 70,
            "soil_moisture": 30,
            "tank_level": 80,
            "leak_detected": False,
        }
        sample.update(changes)
        write_json(self.directory / "sensors.json", sample)

    def commands(self):
        return read_json(self.directory / "commands.json")["on_until"]

    def approval(self, *, approve=True):
        return Decision(self.farm.pending.id, approve, self.replies.append)

    def test_fan_stays_on_until_below_stop_threshold(self):
        for elapsed, temperature, expected in [(0, 26, True), (1, 25.5, True), (2, 24.9, False)]:
            with self.subTest(temperature=temperature):
                self.sample(elapsed, temperature=temperature, humidity=60, soil_moisture=70)
                self.farm.tick(self.now + elapsed)
                self.assertEqual(bool(self.commands()["vent_fan"]), expected)

    def test_approval_is_single_use_and_leak_stops_only_water(self):
        self.sample()
        self.farm.tick(self.now)
        self.assertIsNone(self.commands()["irrigation_pump"])
        approval = self.approval()
        self.farm.tick(self.now + 1, [approval, approval])
        self.assertEqual(self.commands()["irrigation_pump"], self.now + 1 + COMMAND_LEASE)
        self.assertEqual(len(self.replies), 2)
        self.assertNotEqual(self.replies[0], self.replies[1])

        self.sample(2, leak_detected=True)
        self.farm.tick(self.now + 2)
        self.assertIsNone(self.commands()["irrigation_pump"])
        self.assertIsNotNone(self.commands()["vent_fan"])

        restarted = Controller(self.directory, self.config_path, publish=True)
        self.sample(3)
        restarted.tick(self.now + 3, [approval])
        self.assertIsNone(restarted.pending)
        self.assertIsNone(self.commands()["irrigation_pump"])

    def test_mist_approval_checks_updated_humidity(self):
        self.sample(temperature=34, humidity=45, soil_moisture=70)
        self.farm.tick(self.now)
        self.assertEqual(self.farm.pending.device, "cooling_mist")
        approval = self.approval()
        self.sample(1, temperature=34, humidity=80, soil_moisture=70)
        self.farm.tick(self.now + 1, [approval])
        self.assertIsNone(self.commands()["cooling_mist"])
        self.assertIsNone(self.farm.pending)

    def test_expired_and_declined_requests_do_not_run_pump(self):
        for approve, elapsed in [(False, 1), (True, 10)]:
            with self.subTest(approve=approve, elapsed=elapsed):
                self.farm = Controller(self.directory, self.config_path, publish=True)
                self.sample()
                self.farm.tick(self.now)
                reply = self.approval(approve=approve)
                self.sample(elapsed)
                self.farm.tick(self.now + elapsed, [reply])
                self.assertIsNone(self.commands()["irrigation_pump"])
                self.assertIsNone(self.farm.pending)

    def test_expired_sensor_reading_clears_device_commands(self):
        self.sample()
        self.farm.tick(self.now)
        self.farm.tick(self.now + 1, [self.approval()])
        self.assertTrue(all(self.commands()[device] for device in ("vent_fan", "irrigation_pump")))
        self.farm.tick(self.now + 6)
        self.assertFalse(any(self.commands().values()))


class TelegramApprovalTest(unittest.TestCase):
    def test_only_the_configured_account_in_private_chat_can_approve(self):
        bot = Telegram("test", 42, lambda: "status")
        chats = [(43, 42, "private"), (42, 43, "private"), (42, 42, "group"), (42, 42, "private")]
        for sender, chat_id, chat_type in chats:
            bot.handle_update({
                "callback_query": {
                    "id": "button",
                    "message": {"chat": {"id": chat_id, "type": chat_type}},
                    "from": {"id": sender},
                    "data": "yes:1234567890abcdef",
                }
            })
        decision, = bot.get_decisions()
        self.assertTrue(decision.approve)
        self.assertEqual(decision.request_id, "1234567890abcdef")
