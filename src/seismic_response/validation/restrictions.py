"""Exemptions that make a channel or response rule pass without evaluation.

A restriction is a predicate on a channel. ``C1``: state-of-health channel codes.
``C2``: channel types HEALTH, FLAG or MAINTENANCE. ``R1``: responses that contain a
polynomial.
"""

from __future__ import annotations

from collections.abc import Callable

from .model import Channel

Restriction = Callable[[Channel], bool]

SOH_CHANNEL_CODES: frozenset[str] = frozenset({
    "ACE", "ATC", "EX1", "EX2", "EX3", "EX4", "EX5", "EX6", "EX7", "EX8",
    "EX9", "GAN", "GEL", "GLA", "GLO", "GNS", "GPL", "GPS", "GST", "LCA", "LCB", "LCC", "LCD", "LCE", "LCF",
    "LCG", "LCH", "LCI", "LCJ", "LCK", "LCL", "LCM", "LCN", "LCO", "LCP", "LCQ", "LCR", "LCS", "LCT", "LCU",
    "LCV", "LCW", "LCX", "LCY", "LCZ", "LDE", "LDN", "LDZ", "LEE", "LED", "LEO", "LEP", "LII", "LKI",
    "LOG", "LPL", "OAC", "OCF", "QBD", "QBP", "QDG", "QDL", "QDR", "QEF", "QG1", "QGD", "QID", "QLD", "QPD",
    "QRD", "QRT", "QTP", "QTH", "QWD", "SBT", "SCA", "SCB", "SCC", "SCD", "SCE", "SCF", "SCG", "SCH",
    "SCI", "SCJ", "SCK", "SCL", "SCM", "SCN", "SCO", "SCP", "SCQ", "SCR", "SCS", "SCT", "SCU", "SCV", "SCW",
    "SCX", "SCY", "SCZ", "SDG", "SDL", "SDT", "SIO", "SOH", "SMD", "SNI", "SPK", "SPO", "SRD", "SSL", "SSQ",
    "STH", "SWR", "TSA", "TSB", "TSC", "TSD", "TSE", "TSF", "TSG", "TSH", "TSI", "TSJ", "TSK", "TSL", "TSM",
    "TSN", "TSO", "TSP", "TSQ", "TSR", "TSS", "TST", "TSU", "TSV", "TSW", "TSX", "TSY", "TSZ", "TS0", "TS1",
    "TS2", "TS3", "TS4", "TS5", "TS6", "TS7", "TS8", "TS9", "VAP", "VCE", "VCO", "VCQ", "VDT", "VEA", "VEB",
    "VEC", "VED", "VEE", "VEF", "VEG", "VEH", "VEI", "VEJ", "VEK", "VEL", "VEM", "VEN", "VEO", "VEP", "VEQ",
    "VER", "VES", "VET", "VEU", "VEV", "VEW", "VEX", "VEY", "VEZ", "VFP", "VKI", "VPB", "VMA", "VMB", "VMC",
    "VMD", "VME", "VMF", "VMG", "VMH", "VMI", "VMJ", "VMK", "VML", "VMM", "VMN", "VMO", "VMP", "VMQ", "VMR",
    "VMS", "VMT", "VMU", "VMV", "VMW", "VMX", "VMY", "VMZ", "VM0", "VM1", "VM2", "VM3", "VM4", "VM5", "VM6",
    "VM7", "VM8", "VM9",
})  # fmt: skip

HEALTH_CHANNEL_TYPES: frozenset[str] = frozenset({"HEALTH", "FLAG", "MAINTENANCE"})


def is_soh_channel(channel: Channel) -> bool:
    """C1: the channel code is a state-of-health code."""
    return channel.code in SOH_CHANNEL_CODES


def is_health_channel(channel: Channel) -> bool:
    """C2: the channel has a HEALTH, FLAG or MAINTENANCE type, in any case."""
    return any(t is not None and t.upper() in HEALTH_CHANNEL_TYPES for t in channel.types)


def has_polynomial(channel: Channel) -> bool:
    """R1: the response has an InstrumentPolynomial or a Polynomial stage."""
    response = channel.response
    if response is None:
        return False
    return response.instrument_polynomial is not None or any(stage.polynomial is not None for stage in response.stages)


C1_C2: tuple[Restriction, ...] = (is_soh_channel, is_health_channel)
C1_C2_R1: tuple[Restriction, ...] = (*C1_C2, has_polynomial)
