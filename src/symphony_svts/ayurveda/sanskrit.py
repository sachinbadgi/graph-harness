"""Four-boundary deterministic Sanskrit NLP and triple-staging pipeline.

This module is intentionally isolated from ontology, clinical, KG, and
dispatcher modules. Validation uses local allow-lists or injected callbacks.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, FrozenSet, List, Optional, Tuple


class EpistemicType(str, Enum):
    """Epistemic status of a staged triple extracted from Sanskrit text."""

    ASSERTED_ACTION = "ASSERTED_ACTION"
    DOCTRINAL_IDENTITY = "DOCTRINAL_IDENTITY"
    ATTRIBUTIVE_GENITIVE = "ATTRIBUTIVE_GENITIVE"
    COMPOUND_INTERNAL = "COMPOUND_INTERNAL"
    ANAPHORIC_CARRIED = "ANAPHORIC_CARRIED"


@dataclass(frozen=True)
class ParsedToken:
    """A normalized, morphologically tagged Sanskrit token with verse provenance."""

    uri: str
    surface: str
    slp1: str
    lemma: str
    pos: str
    vibhakti: str
    karaka_role: str
    pada: int
    token_idx: int


@dataclass(frozen=True)
class StagedTriple:
    """A candidate knowledge-graph triple staged with epistemic & grounding metadata."""

    subject_id: str
    predicate: str
    object_id: str
    epistemic_type: EpistemicType
    provenance_uri: str
    confidence: float
    grounded: bool
    validation_errors: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class VerseParseResult:
    """Complete output of running a verse through the four-boundary pipeline."""

    uri_prefix: str
    slp1_text: str
    tokens: List[ParsedToken]
    staged_triples: List[StagedTriple]


# ---------------------------------------------------------------------------
# Transliteration (Devanagari & IAST -> SLP1)
# ---------------------------------------------------------------------------

_IAST_MULTI: Tuple[Tuple[str, str], ...] = (
    ("kh", "K"),
    ("gh", "G"),
    ("ch", "C"),
    ("jh", "J"),
    ("ṭh", "W"),
    ("ḍh", "Q"),
    ("th", "T"),
    ("dh", "D"),
    ("ph", "P"),
    ("bh", "B"),
    ("ai", "E"),
    ("au", "O"),
    ("m̐", "~"),
)

_IAST_SINGLE: Dict[str, str] = {
    "a": "a",
    "ā": "A",
    "i": "i",
    "ī": "I",
    "u": "u",
    "ū": "U",
    "ṛ": "f",
    "ṝ": "F",
    "ḷ": "x",
    "ḹ": "X",
    "e": "e",
    "o": "o",
    "ṃ": "M",
    "ṁ": "M",
    "ḥ": "H",
    "k": "k",
    "g": "g",
    "ṅ": "N",
    "c": "c",
    "j": "j",
    "ñ": "Y",
    "ṭ": "w",
    "ḍ": "q",
    "ṇ": "R",
    "t": "t",
    "d": "d",
    "n": "n",
    "p": "p",
    "b": "b",
    "m": "m",
    "y": "y",
    "r": "r",
    "l": "l",
    "v": "v",
    "ś": "S",
    "ṣ": "z",
    "s": "s",
    "h": "h",
    "ḻ": "L",
}

_DEVA_VOWELS: Dict[str, str] = {
    "अ": "a",
    "आ": "A",
    "इ": "i",
    "ई": "I",
    "उ": "u",
    "ऊ": "U",
    "ऋ": "f",
    "ॠ": "F",
    "ऌ": "x",
    "ॡ": "X",
    "ए": "e",
    "ऐ": "E",
    "ओ": "o",
    "औ": "O",
}

_DEVA_CONSONANTS: Dict[str, str] = {
    "क": "k",
    "ख": "K",
    "ग": "g",
    "घ": "G",
    "ङ": "N",
    "च": "c",
    "छ": "C",
    "ज": "j",
    "झ": "J",
    "ञ": "Y",
    "ट": "w",
    "ठ": "W",
    "ड": "q",
    "ढ": "Q",
    "ण": "R",
    "त": "t",
    "थ": "T",
    "द": "d",
    "ध": "D",
    "न": "n",
    "प": "p",
    "फ": "P",
    "ब": "b",
    "भ": "B",
    "म": "m",
    "य": "y",
    "र": "r",
    "ल": "l",
    "व": "v",
    "श": "S",
    "ष": "z",
    "स": "s",
    "ह": "h",
    "ळ": "L",
}

_DEVA_MATRAS: Dict[str, str] = {
    "ा": "A",
    "ि": "i",
    "ी": "I",
    "ु": "u",
    "ू": "U",
    "ृ": "f",
    "ॄ": "F",
    "ॢ": "x",
    "ॣ": "X",
    "े": "e",
    "ै": "E",
    "ो": "o",
    "ौ": "O",
}

_DEVA_SIGNS: Dict[str, str] = {
    "ं": "M",
    "ः": "H",
    "ँ": "~",
    "ऽ": "'",
    "।": ".",
    "॥": "..",
    "०": "0",
    "१": "1",
    "२": "2",
    "३": "3",
    "४": "4",
    "५": "5",
    "६": "6",
    "७": "7",
    "८": "8",
    "९": "9",
}

_DEVA_VIRAMA = "्"


def _has_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in text)


def _transliterate_devanagari_to_slp1(text: str) -> str:
    out: List[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch in _DEVA_CONSONANTS:
            out.append(_DEVA_CONSONANTS[ch])
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt == _DEVA_VIRAMA:
                i += 2
                continue
            if nxt in _DEVA_MATRAS:
                out.append(_DEVA_MATRAS[nxt])
                i += 2
                continue
            out.append("a")
            i += 1
        elif ch in _DEVA_VOWELS:
            out.append(_DEVA_VOWELS[ch])
            i += 1
        elif ch in _DEVA_SIGNS:
            out.append(_DEVA_SIGNS[ch])
            i += 1
        elif ch == _DEVA_VIRAMA:
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _transliterate_iast_to_slp1(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text).lower()
    out: List[str] = []
    n = len(normalized)
    i = 0
    while i < n:
        matched = False
        for digraph, slp_char in _IAST_MULTI:
            if normalized.startswith(digraph, i):
                out.append(slp_char)
                i += len(digraph)
                matched = True
                break
        if matched:
            continue
        ch = normalized[i]
        out.append(_IAST_SINGLE.get(ch, ch))
        i += 1
    return "".join(out)


def to_slp1(text: str) -> str:
    """Deterministically transliterate Devanagari or IAST text to SLP1."""
    if not text:
        return ""

    # Optional vidyut.lipi hook when installed
    try:
        from vidyut.lipi import Scheme, transliterate  # type: ignore[import-not-found]

        src_scheme = Scheme.Devanagari if _has_devanagari(text) else Scheme.Iast
        return transliterate(text, src_scheme, Scheme.Slp1)
    except Exception:
        pass

    if _has_devanagari(text):
        # Handle mixed Devanagari + IAST/ASCII by transliterating Devanagari runs
        parts: List[str] = []
        buf: List[str] = []
        in_deva = False
        for ch in text:
            ch_deva = ("\u0900" <= ch <= "\u097f")
            if ch_deva != in_deva and buf:
                segment = "".join(buf)
                parts.append(
                    _transliterate_devanagari_to_slp1(segment)
                    if in_deva
                    else _transliterate_iast_to_slp1(segment)
                )
                buf.clear()
            in_deva = ch_deva
            buf.append(ch)
        if buf:
            segment = "".join(buf)
            parts.append(
                _transliterate_devanagari_to_slp1(segment)
                if in_deva
                else _transliterate_iast_to_slp1(segment)
            )
        return "".join(parts)

    return _transliterate_iast_to_slp1(text)


# ---------------------------------------------------------------------------
# Local Allow-Lists & Built-In Ayurvedic Lexicon (Zero Cross-Module Imports)
# ---------------------------------------------------------------------------

_ALLOWED_PREDICATES: FrozenSet[str] = frozenset(
    {
        "HAS_RASA",
        "HAS_GUNA",
        "HAS_VIRYA",
        "HAS_VIPAKA",
        "PACIFIES_DOSHA",
        "AGGRAVATES_DOSHA",
        "INDICATED_IN",
        "CONTRAINDICATED_IN",
        "EXHIBITS_KARMA",
        "CAUSES_SAMPRAPTI",
        "AFFECTS_DHATU",
        "AFFECTS_SROTAS",
        "ATTESTED_IN",
    }
)

_ALLOWED_ENTITY_PREFIXES: FrozenSet[str] = frozenset(
    {
        "dravya:",
        "yoga:",
        "rasa:",
        "guna:",
        "virya:",
        "vipaka:",
        "dosha:",
        "dhatu:",
        "srotas:",
        "roga:",
        "karma:",
        "lakshana:",
        "anupana:",
    }
)

_DEFAULT_LEXICON: Dict[str, str] = {
    # Dravyas
    "guqUcI": "dravya:guduci",
    "amftA": "dravya:guduci",
    "aSvaganDA": "dravya:ashwagandha",
    "haridrA": "dravya:haridra",
    "triPalA": "yoga:triphala",
    "tulasI": "dravya:tulasi",
    "nimba": "dravya:nimba",
    "Amalaki": "dravya:amalaki",
    "AmalakI": "dravya:amalaki",
    "pippalI": "dravya:pippali",
    "SuRWI": "dravya:shunthi",
    "brAhmI": "dravya:brahmi",
    # Rasas
    "maDura": "rasa:madhura",
    "maDurA": "rasa:madhura",
    "amla": "rasa:amla",
    "amlA": "rasa:amla",
    "lavaRa": "rasa:lavana",
    "lavaRA": "rasa:lavana",
    "kawu": "rasa:katu",
    "kawukA": "rasa:katu",
    "kawuka": "rasa:katu",
    "tikta": "rasa:tikta",
    "tiktA": "rasa:tikta",
    "kazAya": "rasa:kashaya",
    "kazAyA": "rasa:kashaya",
    # Virya
    "uzRa": "virya:ushna",
    "uzRA": "virya:ushna",
    "SIta": "virya:shita",
    "SItA": "virya:shita",
    # Gunas
    "laGu": "guna:laghu",
    "guru": "guna:guru",
    "snigDa": "guna:snigdha",
    "snigDA": "guna:snigdha",
    "rUkza": "guna:ruksha",
    "rUkzA": "guna:ruksha",
    "tIkzRa": "guna:tikshna",
    "manda": "guna:manda",
    # Vipaka
    "maDuravipAka": "vipaka:madhura",
    "amlavipAka": "vipaka:amla",
    "kawuvipAka": "vipaka:katu",
    # Doshas
    "vAta": "dosha:vata",
    "pitta": "dosha:pitta",
    "kaPa": "dosha:kapha",
    "tridoza": "dosha:tridosha",
    # Rogas / Indications
    "jvara": "roga:jvara",
    "kAsa": "roga:kasa",
    "SvAsa": "roga:shvasa",
    "prameha": "roga:prameha",
    "SoTa": "roga:shotha",
    "kuzWa": "roga:kushtha",
    "AtisAra": "roga:atisara",
    "arSas": "roga:arshas",
    "pARqu": "roga:pandu",
    "krimi": "roga:krimi",
}

_RASA_IDS: FrozenSet[str] = frozenset(
    {"rasa:madhura", "rasa:amla", "rasa:lavana", "rasa:katu", "rasa:tikta", "rasa:kashaya"}
)
_VIRYA_IDS: FrozenSet[str] = frozenset({"virya:ushna", "virya:shita"})
_GUNA_IDS: FrozenSet[str] = frozenset(
    {"guna:laghu", "guna:guru", "guna:snigdha", "guna:ruksha", "guna:tikshna", "guna:manda"}
)
_VIPAKA_IDS: FrozenSet[str] = frozenset({"vipaka:madhura", "vipaka:amla", "vipaka:katu"})
_DOSHA_IDS: FrozenSet[str] = frozenset(
    {"dosha:vata", "dosha:pitta", "dosha:kapha", "dosha:tridosha"}
)

_COMPOUND_SUFFIXES: Tuple[Tuple[str, str], ...] = (
    ("praSamanI", "PACIFIES"),
    ("praSamanaH", "PACIFIES"),
    ("praSamana", "PACIFIES"),
    ("nASinI", "REMOVES"),
    ("nASanaH", "REMOVES"),
    ("nASanam", "REMOVES"),
    ("nASaka", "REMOVES"),
    ("varDinI", "INCREASES"),
    ("varDana", "INCREASES"),
    ("jananI", "GENERATES"),
    ("janaka", "GENERATES"),
    ("harA", "REMOVES"),
    ("haraH", "REMOVES"),
    ("haram", "REMOVES"),
    ("hara", "REMOVES"),
    ("karI", "PRODUCES"),
    ("karA", "PRODUCES"),
    ("kara", "PRODUCES"),
    ("GnI", "REMOVES"),
    ("Gna", "REMOVES"),
)

_PADA_SPLIT_RE = re.compile(r"[।\.\n;|]+")
_PUNCT_STRIP_RE = re.compile(r"^[\s,.;:।॥'\"]+|[\s,.;:।॥'\"]+$")


class SanskritPipeline:
    """Four-boundary deterministic Sanskrit NLP & triple-staging pipeline."""

    def __init__(
        self,
        lexicon: Optional[Dict[str, str]] = None,
        allowed_predicates: Optional[FrozenSet[str]] = None,
        allowed_entity_prefixes: Optional[FrozenSet[str]] = None,
    ) -> None:
        self.lexicon: Dict[str, str] = dict(_DEFAULT_LEXICON)
        if lexicon:
            self.lexicon.update(lexicon)
        self._allowed_predicates = allowed_predicates or _ALLOWED_PREDICATES
        self._allowed_entity_prefixes = allowed_entity_prefixes or _ALLOWED_ENTITY_PREFIXES

    # ------------------------------------------------------------------
    # Boundary 1: URI Assignment & SLP1 Normalization
    # ------------------------------------------------------------------
    def assign_uris(
        self, text: str, corpus: str, section: str, verse: str
    ) -> Tuple[str, str, List[Tuple[str, str, str, int, int]]]:
        """Assign deterministic provenance URIs and transliterate to SLP1."""
        uri_prefix = f"{corpus}:{section}:{verse}"
        if not text or not text.strip():
            return uri_prefix, "", []

        raw_padas = [p.strip() for p in _PADA_SPLIT_RE.split(text) if p.strip()]
        slp1_padas: List[str] = []
        raw_items: List[Tuple[str, str, str, int, int]] = []
        token_idx = 0

        for pada_num, pada_text in enumerate(raw_padas, start=1):
            pada_slp1_tokens: List[str] = []
            for raw_word in pada_text.split():
                cleaned_surface = _PUNCT_STRIP_RE.sub("", raw_word)
                if not cleaned_surface:
                    continue
                slp1_word = to_slp1(cleaned_surface)
                slp1_word = _PUNCT_STRIP_RE.sub("", slp1_word)
                if not slp1_word:
                    continue
                uri = f"{uri_prefix}:{pada_num}:{token_idx}"
                raw_items.append((uri, cleaned_surface, slp1_word, pada_num, token_idx))
                pada_slp1_tokens.append(slp1_word)
                token_idx += 1
            if pada_slp1_tokens:
                slp1_padas.append(" ".join(pada_slp1_tokens))

        return uri_prefix, " | ".join(slp1_padas), raw_items

    # ------------------------------------------------------------------
    # Boundary 2: Sandhi/Samasa Segmentation & Paninian Karaka Tagging
    # ------------------------------------------------------------------
    def _decompose_compound(self, slp1_word: str) -> Optional[Tuple[str, str]]:
        for suffix, _action in _COMPOUND_SUFFIXES:
            if len(slp1_word) > len(suffix) + 1 and slp1_word.endswith(suffix):
                stem = slp1_word[: -len(suffix)]
                return stem, suffix
        return None

    def _infer_vibhakti_and_karaka(
        self, slp1_word: str, is_first_noun: bool, is_compound_stem: bool, is_compound_head: bool
    ) -> Tuple[str, str, str]:
        if is_compound_stem:
            return "NOUN", "samasa_purvapada", "KARMA"
        if is_compound_head:
            return "ADJ", "prathama", "VISESHANA"
        if slp1_word.endswith(("asya", "sya", "AnAm")):
            return "NOUN", "sasthi", "SAMBANDHA"
        if slp1_word.endswith(("ena", "eRa", "AByAm")):
            return "NOUN", "trtiya", "KARANA"
        if slp1_word.endswith(("At", "ByaH")):
            return "NOUN", "pancami", "APADANA"
        if slp1_word.endswith(("e", "izu", "AyAm")):
            return "NOUN", "saptami", "ADHIKARANA"
        if slp1_word.endswith(("am", "An")) and not is_first_noun:
            return "NOUN", "dvitiya", "KARMA"

        canonical = self.lexicon.get(slp1_word, "")
        if canonical.startswith(("rasa:", "guna:", "virya:", "vipaka:")):
            return "ADJ", "prathama", "VISESHANA"
        if is_first_noun:
            return "NOUN", "prathama", "KARTA"
        return "ADJ", "prathama", "VISESHANA"

    def segment_and_parse(
        self, raw_items: List[Tuple[str, str, str, int, int]]
    ) -> List[ParsedToken]:
        """Split Ayurvedic compounds and assign Paninian vibhakti and karaka roles."""
        tokens: List[ParsedToken] = []
        seq_idx = 0
        seen_karta = False

        for base_uri, surface, slp1_word, pada_num, _orig_idx in raw_items:
            uri_base = base_uri.rsplit(":", 1)[0]
            decomp = self._decompose_compound(slp1_word)
            if decomp is not None:
                stem, head = decomp
                pos_s, vib_s, kar_s = self._infer_vibhakti_and_karaka(
                    stem, is_first_noun=False, is_compound_stem=True, is_compound_head=False
                )
                tokens.append(
                    ParsedToken(
                        uri=f"{uri_base}:{seq_idx}",
                        surface=surface,
                        slp1=stem,
                        lemma=stem,
                        pos=pos_s,
                        vibhakti=vib_s,
                        karaka_role=kar_s,
                        pada=pada_num,
                        token_idx=seq_idx,
                    )
                )
                seq_idx += 1

                pos_h, vib_h, kar_h = self._infer_vibhakti_and_karaka(
                    head, is_first_noun=False, is_compound_stem=False, is_compound_head=True
                )
                tokens.append(
                    ParsedToken(
                        uri=f"{uri_base}:{seq_idx}",
                        surface=surface,
                        slp1=head,
                        lemma=head,
                        pos=pos_h,
                        vibhakti=vib_h,
                        karaka_role=kar_h,
                        pada=pada_num,
                        token_idx=seq_idx,
                    )
                )
                seq_idx += 1
                continue

            is_first = not seen_karta
            pos, vibhakti, karaka = self._infer_vibhakti_and_karaka(
                slp1_word,
                is_first_noun=is_first,
                is_compound_stem=False,
                is_compound_head=False,
            )
            if karaka == "KARTA":
                seen_karta = True

            tokens.append(
                ParsedToken(
                    uri=f"{uri_base}:{seq_idx}",
                    surface=surface,
                    slp1=slp1_word,
                    lemma=slp1_word,
                    pos=pos,
                    vibhakti=vibhakti,
                    karaka_role=karaka,
                    pada=pada_num,
                    token_idx=seq_idx,
                )
            )
            seq_idx += 1

        return tokens

    # ------------------------------------------------------------------
    # Boundary 3: Triple Staging & Lemma-Grounding Gate
    # ------------------------------------------------------------------
    def _resolve_lemma(self, lemma: str) -> Optional[str]:
        if lemma in self.lexicon:
            return self.lexicon[lemma]
        # Strip common nominative/feminine endings for lookup
        for suffix in ("A", "aH", "am", "I"):
            if lemma.endswith(suffix) and len(lemma) > len(suffix) + 1:
                stem = lemma[: -len(suffix)] + "a"
                if stem in self.lexicon:
                    return self.lexicon[stem]
                bare = lemma[: -len(suffix)]
                if bare in self.lexicon:
                    return self.lexicon[bare]
        return None

    def _compound_predicate(self, head: str, obj_id: str) -> str:
        for suffix, action in _COMPOUND_SUFFIXES:
            if head == suffix:
                if action in ("REMOVES", "PACIFIES"):
                    if obj_id in _DOSHA_IDS or obj_id.startswith("dosha:"):
                        return "PACIFIES_DOSHA"
                    return "INDICATED_IN"
                if action == "INCREASES" and obj_id.startswith("dosha:"):
                    return "AGGRAVATES_DOSHA"
                if action in ("GENERATES", "PRODUCES", "INCREASES"):
                    return "EXHIBITS_KARMA"
        return "INDICATED_IN"

    def stage_triples(self, tokens: List[ParsedToken]) -> List[StagedTriple]:
        """Stage StagedTriple candidates and enforce the lemma-grounding gate."""
        if not tokens:
            return []

        subject_token: Optional[ParsedToken] = next(
            (t for t in tokens if t.karaka_role == "KARTA"), None
        )
        if subject_token is None:
            return []

        subject_id = self._resolve_lemma(subject_token.lemma)
        subject_grounded = subject_id is not None
        resolved_subject = subject_id or f"ungrounded:{subject_token.lemma}"

        staged: List[StagedTriple] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok is subject_token:
                i += 1
                continue

            # Compound pair: samasa_purvapada + following head
            if tok.vibhakti == "samasa_purvapada" and i + 1 < len(tokens):
                head_tok = tokens[i + 1]
                obj_id = self._resolve_lemma(tok.lemma)
                obj_grounded = obj_id is not None
                resolved_obj = obj_id or f"ungrounded:{tok.lemma}"
                pred = self._compound_predicate(head_tok.lemma, resolved_obj)
                grounded = subject_grounded and obj_grounded
                errors: List[str] = []
                if not subject_grounded:
                    errors.append("ungrounded_subject")
                if not obj_grounded:
                    errors.append("ungrounded_object")
                staged.append(
                    StagedTriple(
                        subject_id=resolved_subject,
                        predicate=pred,
                        object_id=resolved_obj,
                        epistemic_type=EpistemicType.COMPOUND_INTERNAL,
                        provenance_uri=tok.uri,
                        confidence=0.9 if grounded else 0.0,
                        grounded=grounded,
                        validation_errors=errors,
                    )
                )
                i += 2
                continue

            obj_id = self._resolve_lemma(tok.lemma)
            obj_grounded = obj_id is not None
            resolved_obj = obj_id or f"ungrounded:{tok.lemma}"

            epistemic = EpistemicType.DOCTRINAL_IDENTITY
            predicate: Optional[str] = None
            if obj_id in _RASA_IDS or resolved_obj.startswith("rasa:"):
                predicate = "HAS_RASA"
            elif obj_id in _VIRYA_IDS or resolved_obj.startswith("virya:"):
                predicate = "HAS_VIRYA"
            elif obj_id in _GUNA_IDS or resolved_obj.startswith("guna:"):
                predicate = "HAS_GUNA"
            elif obj_id in _VIPAKA_IDS or resolved_obj.startswith("vipaka:"):
                predicate = "HAS_VIPAKA"
            elif tok.karaka_role == "SAMBANDHA":
                predicate = "ATTESTED_IN"
                epistemic = EpistemicType.ATTRIBUTIVE_GENITIVE

            if predicate is not None:
                grounded = subject_grounded and obj_grounded
                errors = []
                if not subject_grounded:
                    errors.append("ungrounded_subject")
                if not obj_grounded:
                    errors.append("ungrounded_object")
                staged.append(
                    StagedTriple(
                        subject_id=resolved_subject,
                        predicate=predicate,
                        object_id=resolved_obj,
                        epistemic_type=epistemic,
                        provenance_uri=tok.uri,
                        confidence=0.95 if grounded else 0.0,
                        grounded=grounded,
                        validation_errors=errors,
                    )
                )
            i += 1

        return staged

    # ------------------------------------------------------------------
    # Boundary 4: Isolated Allow-List / Callback Validation
    # ------------------------------------------------------------------
    def validate_staged_triple(
        self,
        triple: StagedTriple,
        validator: Optional[Callable[[StagedTriple], List[str]]] = None,
    ) -> StagedTriple:
        """Validate a staged triple against local allow-lists or an injected callback."""
        errors: List[str] = list(triple.validation_errors)

        if not triple.grounded:
            if "ungrounded_lemma" not in errors:
                errors.append("ungrounded_lemma")

        if triple.predicate not in self._allowed_predicates:
            errors.append(f"disallowed_predicate:{triple.predicate}")

        if not any(triple.subject_id.startswith(p) for p in self._allowed_entity_prefixes):
            errors.append(f"invalid_subject_prefix:{triple.subject_id}")

        if not any(triple.object_id.startswith(p) for p in self._allowed_entity_prefixes):
            errors.append(f"invalid_object_prefix:{triple.object_id}")

        if not triple.provenance_uri:
            errors.append("missing_provenance_uri")

        if validator is not None:
            errors.extend(validator(triple))

        # Deduplicate preserving order
        deduped = list(dict.fromkeys(errors))
        return StagedTriple(
            subject_id=triple.subject_id,
            predicate=triple.predicate,
            object_id=triple.object_id,
            epistemic_type=triple.epistemic_type,
            provenance_uri=triple.provenance_uri,
            confidence=triple.confidence if not deduped else 0.0,
            grounded=triple.grounded and not deduped,
            validation_errors=deduped,
        )

    def run_verse(
        self,
        text: str,
        corpus: str,
        section: str,
        verse: str,
        validator: Optional[Callable[[StagedTriple], List[str]]] = None,
    ) -> VerseParseResult:
        """Execute all four boundaries on a Sanskrit verse."""
        uri_prefix, slp1_text, raw_items = self.assign_uris(text, corpus, section, verse)
        tokens = self.segment_and_parse(raw_items)
        staged = self.stage_triples(tokens)
        validated = [self.validate_staged_triple(tr, validator=validator) for tr in staged]
        return VerseParseResult(
            uri_prefix=uri_prefix,
            slp1_text=slp1_text,
            tokens=tokens,
            staged_triples=validated,
        )
