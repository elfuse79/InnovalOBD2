"""Prove di decodifica, senza hardware PEAK."""

import unittest

from innovalobd2.decode import (
    decode_boost_bar,
    decode_coolant,
    decode_dtc_pair,
    decode_rpm,
    delivered_torque_nm,
    parse_dtc_payload,
    supported_pids_from_bitmap,
)
from innovalobd2.isotp import IsoTpReassembler, physical_request_id, single_frame
from innovalobd2.obd_client import ObdClient
from innovalobd2.pcan_basic import PcanBasic
from innovalobd2.recorder import SessionRecorder, chart_limits
from innovalobd2.simulator import DemoSource


class DecodeTests(unittest.TestCase):
    def test_rpm(self):
        self.assertEqual(decode_rpm(bytes([0x1A, 0xF8])), 1726.0)

    def test_coolant(self):
        self.assertEqual(decode_coolant(bytes([0x7B])), 83.0)

    def test_torque(self):
        self.assertEqual(delivered_torque_nm(50.0, 400.0), 200.0)
        self.assertIsNone(delivered_torque_nm(50.0, None))

    def test_boost_requires_sensor_bit(self):
        # bit 1 = sensore A. raw 3200 * 0.03125 = 100 kPa = 1 bar
        data = bytes([0x02, 0x00, 0x00, 0x0C, 0x80])
        value, _detail = decode_boost_bar(data)
        self.assertAlmostEqual(value, 1.0)
        missing, detail = decode_boost_bar(bytes([0x00, 0x00, 0x00, 0x0C, 0x80]))
        self.assertIsNone(missing)
        self.assertIn("sensore", detail)

    def test_dtc(self):
        self.assertEqual(decode_dtc_pair(0x03, 0x00), "P0300")
        payload = bytes([0x43, 0x02, 0x03, 0x00, 0x01, 0x71])
        self.assertEqual(parse_dtc_payload(payload, 0x43), ["P0300", "P0171"])

    def test_support_bitmap(self):
        # PID 0x01 e 0x0C supportati nel blocco 0x00
        data = bytes([0x80, 0x10, 0x00, 0x00])
        found = supported_pids_from_bitmap(0x00, data)
        self.assertIn(0x01, found)
        self.assertIn(0x0C, found)
        self.assertNotIn(0x05, found)


class IsoTpTests(unittest.TestCase):
    def test_single_frame_roundtrip(self):
        reasm = IsoTpReassembler()
        frame = single_frame(bytes([0x01, 0x0C]))
        message, need_fc = reasm.feed(0x7E8, frame)
        self.assertFalse(need_fc)
        self.assertEqual(message.payload, bytes([0x01, 0x0C]))

    def test_multiframe(self):
        reasm = IsoTpReassembler()
        first = bytes([0x10, 0x0A, 0x43, 0x04, 0x03, 0x00, 0x01, 0x71])
        message, need_fc = reasm.feed(0x7E8, first)
        self.assertIsNone(message)
        self.assertTrue(need_fc)
        second = bytes([0x21, 0x04, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00])
        message, need_fc = reasm.feed(0x7E8, second)
        self.assertFalse(need_fc)
        self.assertEqual(message.payload, bytes([0x43, 0x04, 0x03, 0x00, 0x01, 0x71, 0x04, 0x20, 0x00, 0x00]))

    def test_flow_id(self):
        self.assertEqual(physical_request_id(0x7E8, False), 0x7E0)
        self.assertEqual(physical_request_id(0x18DAF110, True), 0x18DA10F1)


class SeparationTests(unittest.TestCase):
    def test_real_client_without_adapter_does_not_invent(self):
        client = ObdClient(PcanBasic())
        ok, message = client.connect()
        self.assertFalse(ok)
        self.assertTrue(
            "non collegato" in message.lower()
            or "non trovato" in message.lower()
            or "non è disponibile" in message.lower()
            or "non caricato" in message.lower()
        )
        readings = client.read_live()
        for reading in readings.values():
            self.assertIsNone(reading.value)

    def test_demo_is_labeled_and_oil_is_marked_simulated(self):
        demo = DemoSource()
        readings = demo.read_live()
        self.assertEqual(readings["oil"].source, "simulazione")
        self.assertIsNotNone(readings["rpm"].value)

    def test_chart_limits_include_values_outside_zero_one(self):
        low, high = chart_limits([-18.0, 210.0])
        self.assertLess(low, -18.0)
        self.assertGreater(high, 210.0)
        cold_low, cold_high = chart_limits([-12.0, 4.0])
        self.assertLess(cold_low, 0.0)
        self.assertGreater(cold_high, 1.0)

    def test_chart_and_csv(self):
        import os
        import tempfile

        recorder = SessionRecorder()
        recorder.start("simulazione")
        demo = DemoSource()
        recorder.add(0.0, demo.read_live())
        recorder.add(0.4, demo.read_live())
        recorder.stop()
        with tempfile.TemporaryDirectory() as folder:
            csv_path = os.path.join(folder, "s.csv")
            png_path = os.path.join(folder, "g.png")
            recorder.save_csv(csv_path)
            recorder.save_chart(png_path)
            self.assertGreater(os.path.getsize(csv_path), 20)
            self.assertGreater(os.path.getsize(png_path), 100)
            with open(csv_path, encoding="utf-8-sig") as handle:
                text = handle.read()
            self.assertIn("simulazione", text)
            self.assertIn("Pressione olio motore", text)


if __name__ == "__main__":
    unittest.main()
