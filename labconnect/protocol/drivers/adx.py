"""ADX-HEME-340 on the HL7 v2.3.1 base: the base's rules, nothing more."""

from . import register
from .hl7_231 import HL7v231


@register
class ADXHeme340(HL7v231):
    name = "adx-heme-340"
