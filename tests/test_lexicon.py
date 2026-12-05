import io
import unittest

from pyeos7 import load_lexicon

ATTR_XML = b"""<?xml version="1.0"?>
<parameters>
  <parameter module="3" instance="0" parameter="1" name="Kessel" factor="0.1" unitSymbol="&#176;C" min="-50" max="1350"/>
  <parameter module="3" instance="0" parameter="16" name="VBAT" factor="0,1" unitSymbol="V"/>
</parameters>"""

CHILD_XML = b"""<export xmlns="urn:x">
  <para><id>5.0.12</id><name>Sollwert</name><factor>1</factor><unitSymbol>%</unitSymbol></para>
  <group><para><module>6</module><instance>1</instance><parameter>0x0A</parameter><name>Ofen</name></para></group>
</export>"""


class LexiconTests(unittest.TestCase):
    def test_attribute_style(self):
        lex = load_lexicon(io.BytesIO(ATTR_XML))
        d = lex[(3, 0, 1)]
        self.assertEqual((d.name, d.factor, d.unit, d.min, d.max), ("Kessel", 0.1, "°C", -50, 1350))
        self.assertEqual(lex[(3, 0, 16)].factor, 0.1)
        self.assertAlmostEqual(d.scale(0xFFFFFF9C, signed=True), -10.0)

    def test_child_and_dotted_style(self):
        lex = load_lexicon(io.BytesIO(CHILD_XML))
        self.assertEqual(lex[(5, 0, 12)].name, "Sollwert")
        self.assertEqual(lex[(6, 1, 10)].name, "Ofen")
        self.assertEqual([d.parameter for d in lex.by_module(6)], [10])


if __name__ == "__main__":
    unittest.main()
