import io
import unittest

from pyeos7 import load_lexicon

XML = """<?xml version="1.0" encoding="UTF-8"?>
<gecanNetwork>
  <node id="23" system_type="20">
    <module id="3" num_para="21"><name>Sensor</name>
      <instance id="0"><name>Sensor</name>
        <parameter id="1">
          <name>EOS7_SENSOR_T2</name><value>760</value><defaultValue>0</defaultValue>
          <minValue>-300</minValue><maxValue>1200</maxValue><factor>10</factor>
          <unit nr="0"> °C</unit><unitSymbol>UNIT_CELSIUS</unitSymbol>
          <view id="0"><name>T2</name><longName>Kessel</longName><symbol>EOS7_SENSOR_T2</symbol></view>
        </parameter>
      </instance>
    </module>
    <module id="5"><instance id="0">
      <parameter id="27">
        <name>EOS7_COM_ERROR1</name><minValue>0</minValue><maxValue>32767</maxValue>
        <factor>1</factor><unit nr="21"></unit><unitSymbol>BITFELD</unitSymbol>
        <view id="0"><name>Common_Error1</name>
          <options>
            <option id="0">F01 Fühlerbruch Thermoelement Brennraum</option>
            <option id="2">F03 Fühlerbruch Pt1000 Kessel</option>
          </options><shortName>Fehler1</shortName>
        </view>
      </parameter>
      <parameter id="20">
        <name>EOS7_COM_MSG_ABBRAND</name><minValue>0</minValue><maxValue>11</maxValue>
        <factor>1</factor><unitSymbol>ENUM</unitSymbol>
        <view id="0"><name>Abbrand</name><options><option id="2">Stufe 1 - Anheizen</option></options></view>
      </parameter>
    </instance></module>
  </node>
  <node id="24"><module id="3"><instance id="0"><parameter id="1"><name>OTHER</name></parameter></instance></module></node>
</gecanNetwork>
""".encode()


class LexiconTests(unittest.TestCase):
    def setUp(self):
        self.lex = load_lexicon(io.BytesIO(XML))

    def test_simple_parameter(self):
        d = self.lex[(3, 0, 1)]
        self.assertEqual((d.node, d.symbol, d.name, d.unit, d.unit_symbol), (23, "EOS7_SENSOR_T2", "Kessel", "°C", "UNIT_CELSIUS"))
        self.assertEqual((d.divisor, d.min, d.max), (10.0, -300, 1200))
        self.assertTrue(d.signed)
        self.assertAlmostEqual(d.multiplier, 0.1)
        self.assertEqual(d.scale(760), 76.0)
        self.assertEqual(d.scale(0xFFFFFF9C), -10.0)

    def test_bitfield(self):
        d = self.lex[(5, 0, 27)]
        self.assertTrue(d.is_bitfield)
        self.assertFalse(d.signed)
        self.assertEqual(d.name, "Fehler1")
        self.assertEqual(d.describe(0b101), ["F01 Fühlerbruch Thermoelement Brennraum", "F03 Fühlerbruch Pt1000 Kessel"])
        self.assertEqual(d.describe(0b10), ["bit 1"])

    def test_enum(self):
        d = self.lex[(5, 0, 20)]
        self.assertTrue(d.is_enum)
        self.assertEqual(d.describe(2), "Stufe 1 - Anheizen")
        self.assertEqual(d.describe(5), 5.0)

    def test_only_first_node(self):
        self.assertEqual(len(self.lex), 3)
        self.assertEqual(load_lexicon(io.BytesIO(XML), node=24)[(3, 0, 1)].name, "OTHER")

    def test_by_module(self):
        self.assertEqual([d.parameter for d in self.lex.by_module(5)], [20, 27])


if __name__ == "__main__":
    unittest.main()
