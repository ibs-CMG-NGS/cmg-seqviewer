"""Transcription-factor names of motif databases → gene symbols.

``parse_tf_name`` reads the names HOMER, JASPAR, MEME AME and TOBIAS write;
``TFResolver`` finds the matching genes of an RNA result (human or mouse symbols);
``tf_family`` groups TFs that bind nearly the same motif.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional

_AP1 = ["FOS", "FOSB", "FOSL1", "FOSL2", "JUN", "JUNB", "JUND"]
_NFI = ["NFIA", "NFIB", "NFIC", "NFIX"]
#: names that are not the gene symbol (mostly HOMER's), keyed without case, space, "-", "." or "_"
ALIASES: Dict[str, List[str]] = {
    "PU1": ["SPI1"], "AP1": _AP1, "JUNAP1": ["JUN"], "CJUNCRE": ["JUN"], "FRA1": ["FOSL1"],
    "FRA2": ["FOSL2"], "NFKBP65": ["RELA"], "NFKBP65REL": ["RELA", "REL"],
    "NFKBP50": ["NFKB1"], "NFKBP50P52": ["NFKB1", "NFKB2"], "NFKBP50,P52": ["NFKB1", "NFKB2"],
    "NFKB": ["NFKB1", "RELA"], "ISRE": ["STAT1", "STAT2", "IRF9"], "T1ISRE": ["STAT1", "STAT2", "IRF9"],
    "PU1IRF": ["SPI1", "IRF4", "IRF8"], "PU1IRF8": ["SPI1", "IRF8"], "BZIPIRF": ["BATF", "IRF4"],
    "NFAT": ["NFATC1", "NFATC2", "NFATC3"], "NFATAP1": ["NFATC1", "NFATC2"] + _AP1,
    "STAT5": ["STAT5A", "STAT5B"], "STAT3IL21": ["STAT3"], "CEBP": ["CEBPA", "CEBPB", "CEBPD"],
    "CEBPAP1": ["CEBPB"], "CEBPCEBP": ["CEBPA", "CEBPB"], "CHOP": ["DDIT3"], "CRE": ["CREB1"],
    "NRF2": ["NFE2L2"], "NFE2": ["NFE2"], "NFE2L2": ["NFE2L2"], "CMYC": ["MYC"], "NMYC": ["MYCN"],
    "HIF1A": ["HIF1A"], "HIF1B": ["ARNT"], "HIF2A": ["EPAS1"], "BMAL1": ["BMAL1", "ARNTL"],
    "ARNTL": ["BMAL1", "ARNTL"], "ERE": ["ESR1"], "ERA": ["ESR1"], "ERB": ["ESR2"], "GRE": ["NR3C1"],
    "GR": ["NR3C1"], "ARE": ["AR"], "ARHALFSITE": ["AR"], "TRA": ["THRA"], "THRA": ["THRA"],
    "TRB": ["THRB"], "RARG": ["RARG"], "RARA": ["RARA"], "RXR": ["RXRA", "RXRB"], "RORGT": ["RORC"],
    "RORG": ["RORC"], "RORA": ["RORA"], "REVERB": ["NR1D1"], "LXRE": ["NR1H3", "NR1H2"],
    "FXR": ["NR1H4"], "COUPTFII": ["NR2F2"], "COUPTF1": ["NR2F1"], "COUPTFI": ["NR2F1"],
    "EAR2": ["NR2F6"], "TR4": ["NR2C2"], "NUR77": ["NR4A1"], "NOR1": ["NR4A3"], "NURR1": ["NR4A2"],
    "SF1": ["NR5A1"], "ERRA": ["ESRRA"], "ERRB": ["ESRRB"], "ERRG": ["ESRRG"], "PR": ["PGR"],
    "PPARE": ["PPARG", "PPARA"], "SREBP1A": ["SREBF1"], "SREBP2": ["SREBF2"], "P53": ["TP53"],
    "P63": ["TP63"], "P73": ["TP73"], "BORIS": ["CTCFL"], "OCT4": ["POU5F1"], "OCT2": ["POU2F2"],
    "OCT6": ["POU3F1"], "OCT11": ["POU2F3"], "OCT1": ["POU2F1"], "BRN1": ["POU3F3"],
    "BRN2": ["POU3F2"], "OCT4SOX2TCFNANOG": ["POU5F1", "SOX2"], "OCT4SOX17": ["POU5F1", "SOX17"],
    "E2A": ["TCF3"], "HEB": ["TCF12"], "SCL": ["TAL1"], "TCFL2": ["TCF7L2"],
    "TCF1": ["TCF7"], "HNF6": ["ONECUT1"], "HNF1": ["HNF1A", "HNF1B"], "EKLF": ["KLF1"],
    "LRF": ["ZBTB7A"], "RUNX": ["RUNX1", "RUNX2", "RUNX3"], "RUNXAML": ["RUNX1"],
    "TEAD": ["TEAD1", "TEAD2", "TEAD3", "TEAD4"], "ETS": ["ETS1", "ETS2"], "ETS1DISTAL": ["ETS1"],
    "ETSRUNX": ["ETS1", "RUNX1"], "EWSFLI1FUSION": ["FLI1"], "EWSERGFUSION": ["ERG"],
    "EWSR1FLI1": ["FLI1"], "SPIB": ["SPIB"], "NFY": ["NFYA", "NFYB", "NFYC"], "NF1": _NFI,
    "NF1HALFSITE": _NFI, "TLX": ["NR2E1"], "TATABOX": ["TBP"], "RONIN": ["THAP11"],
    "GFYSTAF": ["ZNF143"], "STAF": ["ZNF143"], "RESTNRSF": ["REST"], "NRSF": ["REST"],
    "BMYB": ["MYBL2"], "AMYB": ["MYBL1"], "CARG": ["SRF"], "HRE": ["HSF1", "HSF2"],
    "AP2GAMMA": ["TFAP2C"], "AP2ALPHA": ["TFAP2A"], "AP4": ["TFAP4"], "SLUG": ["SNAI2"],
    "SNAIL1": ["SNAI1"], "TBET": ["TBX21"], "BRACHYURY": ["TBXT", "T"], "T": ["TBXT", "T"],
    "EBF": ["EBF1", "EBF2"], "XBOX": ["RFX1", "RFX2", "RFX5"], "RFX": ["RFX1", "RFX2", "RFX3"],
    "MAFK": ["MAFK"], "GATASCL": ["GATA1", "TAL1"], "FOXEBOX": ["FOXA1"], "MIXA": ["MIXL1"],
    "BLIMP1": ["PRDM1"], "E2F": ["E2F1", "E2F2", "E2F3"], "GATA": ["GATA1", "GATA2", "GATA3"],
}
#: HOMER's HMG-box "Tcf3" / "Tcf4" are TCF7L1 / TCF7L2; elsewhere TCF3 / TCF4 are the E proteins
_HMG = {"TCF3": "TCF7L1", "TCF4": "TCF7L2"}
_NO_GENE = {"UNKNOWN", "UNKNOWNESCELEMENT", "GFY", "CHR", "SEQBIAS", "EBOX", "PROMOTER"}


def _key(name: str) -> str:
    return re.sub(r"[\s\-._:+]", "", name).upper()


def parse_tf_name(name: object) -> List[str]:
    """Gene symbols named by a motif name, as written there (human or mouse case).

    ``PU.1(ETS)/ThioMac-…/Homer`` → SPI1; ``Ahr::Arnt`` → Ahr, Arnt;
    ``RARA(var.2)`` → RARA; ``MA0002.2_RUNX1`` → RUNX1. An empty list when the motif
    names no factor. A bare JASPAR ID (``MA0002.2``) gives an empty list too.
    """
    text = str(name or "").strip()
    if not text or text.lower() in ("nan", "none"):
        return []
    text = text.split("/")[0]                                     # HOMER: name(family)/source/…
    text = re.sub(r"^(MA|UN|PB|PF|PH|CN|POL|SA|SD)\d{3,}(\.\d+)?[_\s]*", "", text)    # JASPAR ID
    text = re.sub(r"[_\s]*(MA)\d{4}\.\d+$", "", text)            # NAME_MA0002.2 (TOBIAS output)
    text = re.sub(r"\([^)]*\)", "", text).strip(" _")            # (var.2), (ETS)
    text = re.sub(r"_(HUMAN|MOUSE)\b.*$", "", text)              # HOCOMOCO: SPI1_HUMAN.H11MO.0.A
    if not text:
        return []
    if _key(text) in _HMG and "(hmg" in str(name).lower():
        return [_HMG[_key(text)]]
    out: List[str] = []
    if _key(text) in ALIASES:
        return list(ALIASES[_key(text)])
    for part in re.split(r"::|\+", text):
        part = part.strip()
        key = _key(part)
        if not part or key in _NO_GENE:
            continue
        for gene in ALIASES.get(key, [part.replace(".", "-") if re.match(r"(?i)nkx\d", part)
                                      else part]):
            if gene.upper() not in (g.upper() for g in out):
                out.append(gene)
    return out


@lru_cache(maxsize=1)
def _mouse_symbols() -> Dict[str, str]:
    """Human symbol (upper case) → mouse symbol, from the app's ortholog table."""
    try:
        import pandas as pd
        from utils.ortholog_mapper import OrthologMapper
        table = pd.read_csv(Path(OrthologMapper()._path))
        table = table[table["species"] == "mouse"].dropna(subset=["human_symbol", "source_symbol"])
        return dict(zip(table["human_symbol"].str.upper(), table["source_symbol"]))
    except Exception:  # noqa: BLE001 — without the table, names are matched by case only
        return {}


class TFResolver:
    """Finds a TF's gene among the symbols of one RNA result.

    Case is ignored (``RELA`` = ``Rela``). A human name whose mouse gene is called
    differently (TP53 → Trp53, ZNF143 → Zfp143) is found through the ortholog table.
    """

    def __init__(self, symbols: Iterable[object]):
        self._by_upper = {}
        for s in symbols:
            if isinstance(s, str) and s:
                self._by_upper.setdefault(s.upper(), s)

    def gene(self, tf: str) -> Optional[str]:
        found = self._by_upper.get(tf.upper())
        if found is None:
            other = _mouse_symbols().get(tf.upper())
            found = self._by_upper.get(other.upper()) if other else None
        return found

    def genes(self, motif_name: object) -> List[tuple]:
        """[(TF as written, gene in the RNA result or None)] for a motif name. Of two names
        for one gene (BMAL1 / ARNTL) only the one that is found is kept."""
        parts = [(tf, self.gene(tf)) for tf in parse_tf_name(motif_name)]
        synonyms = {"BMAL1", "ARNTL"}, {"TBXT", "T"}
        for pair in synonyms:
            hit = [p for p in parts if p[0].upper() in pair]
            if len(hit) == 2:
                keep = next((p for p in hit if p[1]), hit[0])
                parts = [p for p in parts if p not in hit or p is keep]
        return parts


#: families whose members bind nearly the same sequence, so a motif cannot tell them apart
FAMILIES = [
    ("AP-1", r"FOS|FOSB|FOSL[12]|JUN|JUN[BD]|BATF[23]?|JDP2"),
    ("NF-κB", r"RELA|RELB|REL|NFKB[12]"),
    ("IRF", r"IRF\d+|PRDM1"),
    ("STAT", r"STAT\d[AB]?"),
    ("ETS", r"ETS[12]|ERG|FLI1|FEV|ETV\d+|ELK[1-4]|ELF[1-5]|GABPA|SPI1|SPIB|SPIC|EHF|ERF|SPDEF"),
    ("C/EBP", r"CEBP[ABDEG]|DBP|HLF|TEF|NFIL3"),
    ("CREB/ATF", r"CREB\d*(L\d)?|CREM|ATF\d+|DDIT3|XBP1"),
    ("MAF/NRF", r"MAF[ABFGK]?|NFE2(L[123])?|BACH[12]|NRL"),
    ("RUNX", r"RUNX[123]|CBFB"),
    ("GATA", r"GATA[1-6]"),
    ("KLF/SP", r"KLF\d+|SP[1-9]"),
    ("EGR", r"EGR[1-4]|WT1"),
    ("FOX", r"FOX[A-S]\d+[AB]?(L\d)?"),
    ("SOX", r"SOX\d+|SRY"),
    ("TEAD", r"TEAD[1-4]"),
    ("NFAT", r"NFATC[1-4]|NFAT5"),
    ("NFI", r"NFI[ABCX]"),
    ("NF-Y", r"NFY[ABC]"),
    ("MEF2", r"MEF2[A-D]"),
    ("SMAD", r"SMAD[1-9]"),
    ("TCF/LEF", r"TCF7(L[12])?|LEF1"),
    ("E2F", r"E2F[1-8]|TFDP1"),
    ("RFX", r"RFX[1-8]"),
    ("POU", r"POU\dF\d(B)?"),
    ("MYC/MAX/USF", r"MYC|MYCN|MAX|MXI1|MNT|MLX|MLXIPL|USF[12]|MITF|TFE[3BC]|TFEB|TFEC|SREBF[12]"
                     r"|CLOCK|BMAL1|ARNTL|NPAS2|BHLHE4[01]|HEY[12L]|HES\d"),
    ("HIF/AHR", r"HIF1A|EPAS1|AHR|ARNT2?|SIM[12]|NPAS4"),
    ("bHLH (E-box)", r"TCF(3|4|12|21)|TAL1|LYL1|ASCL[12]|ATOH[17]|NEUROD[12]|NEUROG[12]|OLIG[1-3]"
                     r"|MYOD1|MYOG|MYF[56]|PTF1A|TWIST1|HAND[12]|MSC|FERD3L|NHLH[12]|BHLHE2[23]|BHLHA15|TFAP4"),
    ("Snail/ZEB", r"SNAI[123]|ZEB1|SCRT[12]"),
    ("AP-2", r"TFAP2[A-E]"),
    ("p53", r"TP(53|63|73)|TRP(53|63|73)"),
    ("Nuclear receptor (steroid)", r"NR3C[12]|AR|PGR"),
    ("Nuclear receptor (other)", r"NR\d[A-Z]\d|ESR[12]|ESRR[ABG]|RAR[ABG]|RXR[ABG]|PPAR[ADG]|THR[AB]"
                                 r"|ROR[ABC]|VDR|HNF4[AG]"),
    ("HOX and other homeobox", r"HOX[A-D]\d+|CDX[124]|EMX[12]|EN[12]|DLX\d|MSX[123]|LHX\d|NKX\d-\d"
                               r"|PAX\d|PDX1|OTX[12]|GSC2?|PITX\d|MEIS[123]|PBX[123]|TGIF[12]|ALX\d|ISL[12]"),
    ("T-box", r"TBX\d+|TBXT|T|EOMES|TBR1|MGA"),
    ("ONECUT", r"ONECUT[123]|CUX[12]"),
    ("HNF1", r"HNF1[AB]"),
    ("HSF", r"HSF[124]"),
    ("ZIC/GLI", r"ZIC[1-5]|GLI[123S]+\d?"),
]
_FAMILIES = [(name, re.compile(rf"(?:{pattern})$", re.IGNORECASE)) for name, pattern in FAMILIES]


def tf_family(symbol: object) -> str:
    """Family of a TF symbol, "" when it is not in the list."""
    text = str(symbol or "")
    return next((name for name, pattern in _FAMILIES if pattern.match(text)), "")
