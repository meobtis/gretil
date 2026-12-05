"""What each text's labels and numbers are. Decided text by text from the source files.

For a text (id without "sa_"):
  page     references to the printed page or manuscript folio, written in brackets, or alone in a note: removed
  remove   other page and folio references, removed wherever they stand
  start    line numbers at the start of a source line: removed
  sub      other rewritings of a reference code (pattern, replacement)
  tail     per-line codes at the start of a line that number a verse: the number goes once to the verse's end
  section  per-line codes that name the section: a heading where it changes
  heads    per-line codes at the start of a line that number a passage: the number stays at the start, as a paragraph
  merge_tail  source paragraphs whose `tail` codes have one number are one stanza
  mode     "join": lines are manuscript or printed-edition lines, joined into paragraphs; "lines": every line is an entry;
           "stanza": verse lines, a stanza ending with its number
  indented  a number indented in the source is a section number, not a manuscript line number
  page_join  a code at the start of a paragraph that stands where a printed page begins: the broken verse or sentence
           is put together again
  wrapped  the source tags wrapped lines of running prose as verse lines
  title    the text's title, where GRETIL's header has it damaged
  chars, drop, at_notes, tex, comments, bhela  repairs to the source text (see repairs.py)
"""

import re
from dataclasses import dataclass, field
from typing import List

from .sigla import OWN, PAGED


@dataclass
class Profile:
    file_id: str
    own: List[str] = field(default_factory=list)
    page: List[str] = field(default_factory=list)
    remove: List[str] = field(default_factory=list)
    start: List[str] = field(default_factory=list)
    sub: List[tuple] = field(default_factory=list)
    tail: List[str] = field(default_factory=list)
    section: List[str] = field(default_factory=list)
    line_end: List[str] = field(default_factory=list)  # a verse code closing every line of its verse
    echo: str = ""  # a line holding only a verse number that the verse repeats at its end
    mode: str = ""
    verbatim: bool = False
    heads: List[str] = field(default_factory=list)
    merge_tail: bool = False
    indented: bool = False
    page_join: str = ""
    wrapped: bool = False
    title: str = ""
    chars: List[tuple] = field(default_factory=list)
    drop: List[str] = field(default_factory=list)
    at_notes: bool = False
    tex: bool = False
    comments: str = ""
    bhela: bool = False


def P(**kw):
    return kw


def pg(*patterns, **kw):
    return dict(page=list(patterns), **kw)


N = r"\d+(?:[.,]\d+)*"
FOLIO_GBM = r"\(\s*\d+[rv]\d*\s*=\s*GBM[^()]*\)"
MSV = [r"MSV,? ?(?:[IVX]+|Wi) ?[\d.\-]*", r"\d+[rv]\d* ?= ?GBM[ \d.]+", r"GBM \d[\d.a-z]*(?:[\-–]\d[\d.]*)?(?: [a-z]+\. frg\.)?(?:;[ ]?MSV[^()\[\]]*)?", r"A \d+[ab]\d*"]
# a section's list of folios and pages: "Ms.2a1L, Sh.5-3, W.*60-33, P.4a2, D.3b4, N.4b6, Co.3b5, Ch.396b15"
CONCORDANCE = (r"\s*\bMs[.\-]\s?(?:-|[\w\[\]/+*'()]+(?:-[\w\[\]]+)?)(?:\s?[LMR](?![A-Za-z]))?"
               r"(?:\s*[,;]\s*(?:(?:Sh|W|PA?|D|N|Co|Ch|T)\.?\s?[*'|]*"
               r"(?:-|[A-Z]?-?\d[\w.\-/*'+\[\]]*)))*")
LINE5 = dict(start=[r"\d{5}\s+"], mode="join")
MSLINE = dict(start=[r"[rv]?\d{1,2}\s+(?=\S)"], mode="join")

# the same list however its first entries are typed, up to the Taisho reference that closes it
CONCORDANCE_TO_CH = (r"\s*(?:\bMs[.\- ]|\bSh\.|\bW[./\\*]|\bP[.A]\d|\bD\.\d|\bN\.\s?\d|\bCo[.,]\d|\b\d[ab]\d[LMR],)"
                     r"[^/\"]{0,140}?\bCh\.\s?\d{3}[abc]\d+(?:-\d*[abc]?\d+)?")

PROFILES = {
    # Buddhist texts: printed-edition pages in brackets
    "AryazUra-jAtakamAlA": pg(r"Vaidya \d+"),
    "AyuHparyantasUtra": pg(r"GBM [\d.]+"),
    "aSTAdazasAhasrikA-prajJApAramitA55-82": pg(r"AdSPG [IVX]+ \d+"),
    "aSTasAhasrikA-prajJApAramitA": pg(r"Vaidya \d+"),
    "abhayAkaragupta-niSpaNNayogAvali": pg(r"Am \d+"),
    "abhidharmasamuccayabhASya": pg(r"Abhidh-s-bh \d+"),
    "abhisamAcArikadharma": pg(r"J\.\d+(?:\.\d+)?", r"[IVX]+\.p\.\d+", r"\d+[ab]\d+",
                               remove=[r"\s*Ms\.\d+[ab]\d+(?:-\d*[ab]?\d+)?", r"\s*\(J\. ?[\d.]+\);?",
                                       r";?\s*Ch\.\d+[abc]\d+(?:-\d*[abc]?\d+)?"]),
    "ajitasenavyAkaraNa": pg(r"Asv \d+"),
    "ajitasenavyAkaraNa-alt": pg(r"Asv \d+"),
    "amRtAkara-catuHstavasamAsArtha": pg(r"Css \d+"),
    "asaGga-abhidharmasamuccaya": pg(r"Abhidh-s \d+"),
    "asaGga-mahAyAnasUtrAlaMkAra-comm": pg(r"Msa \d+"),
    "asaGga-mahAyAnasUtrAlaMkAra": pg(r"MSA_Bagchi \d+"),
    "asaGga-zrAvakabhUmi-edshukla": pg(r"Śbh_Sh:? ?\d+"),
    "azokAvadAna": pg(r"A-av \d+"),
    "bhaiSajyaguruvaidUryaprabharAjasUtra": pg(r"BhgSū, Vaidya \d+"),
    "bhaiSajyavastu": pg(*MSV, r"fol\.\s*\d+[rv]\d*(?:\s*=\s*GBM[ \d.]+(?:;\s*MSV[ ,A-Za-z]*[\divxl.\-]+)?)?", remove=[FOLIO_GBM, r"\(fol\.\s*\d+[rv]\d*[^()]{0,40}\)"],
                       start=[r"\d+[rv]\d+:\s*", r"fol\.\s*\d+[rv]\d*\s*:\s*"]),
    "bhikSuNIkarmavAcanA": pg(r"BhīKaVā \d+[ab]\d*"),
    "buddhabalAdhAnaprAtihAryavikurvANanirdezasUtra": pg(r"BuBal \d+"),
    "carmavastu": pg(*MSV, remove=[FOLIO_GBM, r"\(\d+[rv] = GBM[^()]*\)"]),
    "cIvaravastu": pg(*MSV, remove=[FOLIO_GBM]),
    "karmavastu": pg(*MSV, remove=[FOLIO_GBM]),
    "kozAmbakavastu": pg(*MSV, remove=[FOLIO_GBM]),
    "pArivAsikavastu": pg(*MSV, remove=[FOLIO_GBM]),
    "poSadhavastu": pg(*MSV, r"Poṣ-v \d{2,}", remove=[FOLIO_GBM], sub=[(r"Poṣ-v (?=\d+\.)", "")]),
    "poSadhasthApanavastu": pg(*MSV, remove=[FOLIO_GBM]),
    "pudgalavastu": pg(*MSV, remove=[FOLIO_GBM]),
    "pANDulohitakavastu": pg(*MSV, r"Pāṇḍ-v \d+", remove=[FOLIO_GBM], sub=[(r"Pāṇḍ-v (?=§)", "")]),
    "kaThinavastu": pg(*MSV, r"Matsumura \d+", remove=[FOLIO_GBM]),
    "zayanAsanavastu": pg(*MSV, r"Śay-v \d+", remove=[FOLIO_GBM]),
    "adhikaraNavastu": pg(*MSV, r"Adhik-v \d+", remove=[FOLIO_GBM], start=[r"\d{1,2}\s+(?=\.)"]),
    "pravAraNAvastu": pg(*MSV, r"Pravā-v \d+", remove=[FOLIO_GBM], sub=[(r"Pravā-v (?=J? ?\d+\.)", "")]),
    "pravrajyAvastu": pg(*MSV, r"Pravr-v(?: [IVX]+)? ?\d*(?:; ?GBM[^()]*)?",
                         remove=[FOLIO_GBM, r"\(Pravr-v [^()]*GBM[^()]*\)"],
                         start=[r"\d+[rv]\d+\s*(?:\(Pravr-v[^()]*\))?:?\s*"]),
    "saGghabhedavastu": pg(r"SBV [IVX]+ \d+", *MSV),
    "varSAvastu": pg(*MSV, remove=[FOLIO_GBM, r"\(\d+[rv] = GBM[^()]*\)"]),
    "dazabhUmikasUtra": pg(r"Dbh \d+"),
    "dharmaskandha": pg(r"DhskD \d+[rv]\d*"),
    "dvAviMzatyavadAnakathA": pg(r"Dak: ?\d+", sub=[(r"Dak[._](\d+)_(?=\d)", r"\1.")]),
    "divyAvadAna": dict(start=[r"\d{3}\.\d{3}\.\s*"], remove=[r"<\d+>"]),
    "ekAdazamukha": pg(r"Em \d+"),
    "ekAdazamukhahRdaya": dict(heads=[r"^ñ(?P<num>\d+\.\d+)\s+"], tex=True, comments="inline"),
    "gaNDavyUhasUtra": pg(r"Gv \d+"),
    "jJAnAlokAlaMkArasUtra": pg(r"JĀA \d+", remove=[r"(?<=\d)\s+Ms\.\s?[\d\-].*$"]),
    "jayarakSita-sphuTArthA-zrIghanAcArasaMgrahaTIkA": pg(r"SŚ \d+"),
    "jitAri-hetutattvopadeza": pg(r"Htu \d+"),
    "kAraNDavyUha": pg(r"Vaidya \d+"),
    "kamalazIla-bhAvanAkrama": pg(r"Bhk \d+"),
    "karmavibhaGgopadeza": pg(r"KVU, Vaidya \d+"),
    "karuNApuNDarIkasUtra": pg(r"KpSū \d+"),
    "kAzyapaparivartasUtra": pg(r"KP-SI P/\d+[AB]?", remove=[r"^fol\.\s*\d+[rv](?:\s*\(KP-SI P/\d+[AB]?\))?;?"],
                                indented=True, **MSLINE),
    "kAzyapaparivartasUtra-alt": dict(sub=[(r"^KP\.(?=\d)", "")]),
    "lalitavistara": pg(r"Vaidya \d+"),
    "larger-prajJApAramitA": pg(r"LPG \d+[rv]"),
    "larger-prajJApAramitA-edchoong": dict(remove=[r"\[GBM [^\]]*\]"], start=[r"\d{1,2}\s+"], mode="join"),
    "mahAkarmavibhaGga": pg(r"MKV \d+"),
    "mahAmAyUrIvidyArAjJI": pg(r"Mmvr Taku \d+"),
    "mahAsAhasrapramardanI": pg(r"Msp \d+"),
    "mahAsaMnipAtaratnaketudhAraNIsUtra": pg(r"Kurumiya \d+"),
    "mahAsaMnipAtaratnaketudhAraNIsUtra1-610-11": pg(r"Dutt \d+"),
    "maJjuzrImUlakalpa": pg(r"Vaidya \d+"),
    "mahAsudarzanAvadAna": pg(r"GBM [\d.]+", sub=[(r"MSuAv (?=\[)", "")]),
    "mahAmaNivipulavimAnavizvasupratiSThitaguhyaparamarahasyakalparAjadhAraNI":
        dict(remove=[r"GBM \d+ \(\d+[rv]\)"], start=[r"\d{1,2}\s+"], mode="join"),
    "mekhalAdhAraNI": pg(r"MDh_GBM [\d.]+"),
    "pAMzupradAna-avadAna": dict(remove=[r"GBM \d+\.\d+\s*"]),
    "devatAsUtra-and-alpadevatAsUtra": pg(r"(?:Ds|Ads); GBM [\d.]+", r"GBM [\d.]+"),
    "rASTrapAlaparipRcchA": pg(r"Vaidya, RP \d+"),
    "rASTrapAlasUtra": dict(start=[r"[rv]\d+\s+"]),
    "ratnagotravibhAga": pg(r"Rgv \d+"),
    "ratnAkarazAnti-bhramaharanAma-hevajrasAdhana": pg(r"BhrHe \d+"),
    "ratnakIrti-kSaNabhaGgasiddhi-vyatirekAtmikA": dict(start=[r"\(\d+\.\d+\)\s*"]),
    "ratnakIrti-nibandhAvalI": dict(remove=[r"\(#Nibandh \d+#\)"]),
    "upAyahRdaya": dict(remove=[r"\(#Uh \d+#\)"]),
    "saddharmalaGkAvatArasUtra": pg(r"Vaidya \d+"),
    "saddharmapuNDarIkasUtra": pg(r"Vaidya \d+"),
    "samAdhirAjasUtra": pg(r"Vaidya \d+"),
    "samAdhirAjasUtratransliteration-1-111315-22": dict(start=[r"\d{4}-\d+\s+"], mode="join"),
    "saptazatikA-prajJApAramitA": pg(r"SaptaŚ, Vaidya \d+"),
    "sarvadurgatiparizodhanatantra": pg(r"Sdp \d+"),
    "sarvatathAgatAdhiSThAnavyUhasUtra": pg(r"Dutt \d+"),
    "sitAtapatrA": pg(r"Sitā \d+"),
    "suvarNaprabhAsasUtra": pg(r"Bagchi \d+"),
    "suvikrAntavikrAmiparipRcchA": pg(r"Vaidya \d+"),
    "tarkazAstra": pg(r"Tś \d+"),
    "vidyAkarazAnti-tarkasopAna": pg(r"Ts \d+"),
    "vinayasUtra": dict(remove=[r"\[\d+[ab]\d+\]"]),
    "vinayasUtra-1pravrajyAvastu": pg(r"VinSū \d+", remove=[r"\[\d+[ab]\d+\]"]),
    "vizvantarAvadAna": pg(r"Viśv \d+"),
    "zrImahAdevIvyAkaraNa": pg(r"Śmdv \d+"),
    "zAlistambasUtra": pg(r"ŚālSū, Vaidya \d+"),
    "madhyamakazAlistambasUtra": pg(r"MŚālSū, Vaidya \d+"),
    "arthavinizcayasUtra": pg(r"AvSū, Vaidya \d+"),
    "prajJAkaramati-bodhicaryAvatArapaJjikA": pg(r"Bcp \d+"),
    "vasubandhu-madhyAntavibhAgakArikAbhASya": pg(r"Mvbh \d+"),
    "vasubandhu-abhidharmakozabhASya": dict(remove=[r"\[\d{3}\|\d{2}(?:-\d{3}\|\d{2})?\]"]),
    "vajracchedikA-prajJApAramitA": pg(r"Vajr, Vaidya \d+"),
    "vajracchedikA-prajJApAramitA-frag": dict(remove=[r";\s*folio [\drv\-]+", r"\s*\(Cz [^()]*\)"]),
    "vajracchedikA-prajJApAramitA-gilgit": dict(remove=[r"\s*\([^()]*Cz [^()]*\)"]),
    "tathAgatabimbakArApaNasUtra": pg(r"Tbks \d+[rv]\d*"),
    "yazomitra-sphuTArthA-abhidharmakozavyAkhyA": pg(r"Abhidh-k-vy \d+", r"Tib\. \d+[ab]"),
    "zatasAhasrikA-prajJApAramitA-2": pg(r"ŚsP[_ ]II-\d[_ ]\d+", remove=[r"\[K\. ?\d[^\]]*\]", r"^ŚsP II-\d \d+$"]),
    "zrAvakabhUmi": pg(r"Śbh [IVX]+ \d+", remove=[CONCORDANCE_TO_CH, CONCORDANCE]),
    "paJcaviMzatisAhasrikA-prajJApAramitA1-8": pg(r"PSP\d?(?:-\d)?[_:]? ?\d+(?::\d+)?",
                                                  remove=[r"\(PSP[\d_\-]*:? ?\d+(?::\d+)?\)", r"^PSP\d(?:-\d)?: ?\d+$"]),
    "paJcaviMzatisAhasrikA-prajJApAramitA1": LINE5,
    "durvekamizra-dharmottarapradIpa": pg(r"DhPr(?: p\.)? ?\d+", remove=[r"\[\d+[ab]\]"]),
    "durvekamizra-hetubinduTIkAloka": dict(remove=[r"\{p\. ?\d+\}", r"\[\d+[ab]\]"]),
    "arcaTa-hetubinduTIkA-edsanghavi": dict(remove=[r"\{p\. ?[\d.]+\}", r"\[[ST]\. ?\d+[ab]\.?\]"]),
    "arcaTa-hetubinduTIkA": pg(r"Hbṭ \d+"),
    "dharmakIrti-hetubindu-edsteinkellner": LINE5,
    # in the Pramāṇavārttika, Nyāyabindu and Sambandhaparīkṣā the five figures are chapter and kārikā or sūtra
    "dharmakIrti-nyAyabindu": dict(heads=[r"^0(?P<ch>[1-9])(?P<v>\d{3})\s+"]),
    "dharmakIrti-pramANavArttikakArikA": dict(tail=[r"^0(?P<ch>[1-9])(?P<v>\d{3})\s+"], merge_tail=True),
    "dharmakIrti-pramANavArttisvavRtti": LINE5,
    "dharmakIrti-subandhaparIkSA-1-25": dict(tail=[r"^000(?P<v>\d\d)\s+"], merge_tail=True),
    "dharmakIrti-vAdanyAya": LINE5,
    "buddhist-yoga-manual": dict(remove=[r"^YL \d+[RV]\d+(?: - \d+ Akṣaras -)?\s*"], **MSLINE),
    "fragments-of-prajJApAramitA-texts": MSLINE,
    "dramatic-fragments-buddhist": dict(start=[r"[ABrv]\d{1,2}\s+", r"\d{1,2}\s+(?=///)", r"\d{1,2}\s+(?=\S)"], mode="join"),
    "kumAralAta-kalpanAmaNDitikA": dict(start=[r"\d{0,3}[rv]\d{1,2}\s+", r"[ab]\d{1,2}\s+(?=\S)", r"\d{1,2}\s+(?=\S)"], mode="join"),
    "zAkyabuddhi-pramANavArttikaTIkA": MSLINE,
    "bower-manuscript": MSLINE,
    "vasudhArAdhAraNI-gilgit": MSLINE,
    "saMyuktAgama-966-972-according-to-the-chinese-canon": dict(remove=[r"Bl\. \d+[VR]\d+(?:-[VR]?\d+)?"]),
    "smaller-sukhAvatIvyUha": dict(remove=[r"P--O\.\d+:J\.\d+"]),
    "prAtimokSasUtra-of-the-mahAsAMghikas": dict(sub=[(r"PrMoSū\(Mā\)_", "")]),
    "prAtimokSasUtra-of-the-lokottaravAdimahAsaGghika": dict(sub=[(r"PrMoSū\(Mā-L\)_?", "")]),
    "prAtimokSasUtra-of-the-sarvAstivAdins": dict(sub=[(r"PrMoSū_(?=[^\W\d_])", "")]),
    # the codes are the pages of Senart's three volumes
    "mahAvastu-avAdana": dict(remove=[r"\[_?Mvu?_[\d.]*_?\]_*", r"_{2,}"], page_join=r"\[_?Mvu?_"),
    # other texts
    "AnandabhaTTa-vallAlacarita": dict(remove=[r"\[\[\d+\]\]"]),
    "ApastambadharmasUtra": dict(sub=[(r"^Ap(\d+(?:\.\d+)*(?:-\d+)?)/\s*", r"\1 ")]),
    "baudhAyanadharmasUtra": dict(sub=[(r"^Baudh(\d+(?:\.\d+)*(?:-\d+)?)/\s*", r"\1 ")],
                                  tail=[r"Baudh(?P<num>\d+(?:\.\d+)*(?:-\d+)?)(?P<pada>ab|cd|ef|[a-f])/"]),
    "IzvarakRSNa-sAMkhyakArikA-comm": pg(r"p\. ?\d+"),
    "IzvarakRSNa-sAMkhyakArikA": dict(mode="lines"),
    "RgvedakhilAni": dict(remove=[r"\.?\(\.?p\.\d+\.?\)\.?"]),
    "atharvaprAyazcittAni": dict(sub=[(r"AVPr_(\d+\.\d+):[\d\-/]+", r"\1"), (r"^\(\d+/\d+(?:-\d+)?\)\s*", "")]),
    "gautama-nyAyasUtra-comm2": dict(remove=[r"\(\s*\d+\s*/\s*\d+\s*\)"]),
    "gautama-nyAyasUtra-comm": dict(remove=[r"^%\s*p\.\s*\d+\s*$"]),
    "jIvagosvAmin-rAdhAkRSNArcanadIpikA": dict(remove=[r"\(end page \d+\)"]),
    "amarasiMha-nAmaliGgAnuzAsana": dict(section=[r"^\((?P<num>\d+\.\d+)\.\d+\)\s*"], mode="lines"),
    "paJcaviMzabrAhmaNa": dict(sub=[(r"\(PB (?=\d)", "(")]),
    "bhagavadgItA-4comm": dict(sub=[(r"^BhG (?=\d)", "")]),
    # "p.4.1ab/." numbers the passages of the first part, "u1.13ab/." those of the second
    "zArdUlakarNAvadAna": dict(tail=[r"^(?:p\.|(?=u\d))(?P<num>u?\d+\.\d+)(?P<pada>[a-f]+)\.?/\.?\s*"],
                               heads=[r"^(?:p\.|(?=u\d))(?P<num>u?\d+\.\d+)\.?/?\.\s*"], merge_tail=True,
                               remove=[r"\(p\.\d+\)"], comments="rubric"),
    "mAlinIvijayottaratantra": dict(tail=[r"^(?P<num>\d+\.\d+)(?P<pada>ab|cd|ef):\s*"], mode="stanza"),
    "pANini-aSTAdhyAyI-alt": dict(mode="lines"),
    "bhaTTanArAyaNa-veNIsaMhAra": dict(echo=r"^VERSE_(?P<num>\d+(?:\.\d+)*)$"),
    "sAmavedasaMhitA": dict(tail=[r"^(?P<num>\d \d \d \d\d \d\d)(?P<pada>[a-z]) "], mode="stanza"),
    "chandoviciti": dict(mode="lines", sub=[(r"ChV_(?=[IVX])", "")]),
    "kAlidAsa-raghuvaMza-kashm1-6": dict(sub=[(r"Ragh\(K\)_(?=\d)", "")]),
    "viSNudharma": dict(line_end=[r"__Vdha[_ ]?(?P<num>[\w.*,\-]*[\w*])"], mode="stanza"),
    "pataJjali-vyAkaraNamahAbhASya": dict(remove=[r"K[AĀ]_[IVX]+,[\d.\-]+ Ro_[IVX]+,[\d\-]+\s*(?:\{\d+/\d+\})?",
                                                  r"\{\d+/\d+\}"],
                                          section=[r"^\((?P<num>(?:P|Pas|Śs)_[\d.,\-]+)\)\s*"]),
    # legacy HTML
    "avs___u": dict(sub=[(r"^(\(AVŚ_\d+,\d+\.\d+)(\[[\d.]+\])([^\W\d_]*\))\s*", r"\1\3 \2 ")], section=[r"^\(AVŚ_(?P<num>\d+,\d+)\.\d+[^\W\d_]*\)\s*"]),
    "maitrs_au": dict(remove=[r"\[Page [IVX]+,\d+\]"], sub=[(r"MS_(?=\d)", "")]),
    "mvir_sau": dict(remove=[r"\{MV-S_\d+(?: ?\(\"\d+\"\))?\}"]),
    "jvkasipu": dict(remove=[r"\[#\d+\]"], sub=[(r"JKv_(?=\d)", "")]),
    "saivrliu": dict(verbatim=True, mode="lines"),
    "hv_cumiu": dict(verbatim=True, mode="lines"),
    "gorst_iu": dict(verbatim=True, mode="lines"),
    "mrgt14iu": dict(verbatim=True, mode="lines"),
}
# the same texts with accents, and without the analysis
PROFILES["avs_acu"] = PROFILES["avs___u"]
PROFILES["maitrs_pu"] = PROFILES["maitrs_au"]

# Further page and folio references, added to what a text's profile already says.
MORE = {
    "vAtsyAyana-kAmasUtra-ednirnaya": dict(page=[r"p\.\s?\d+"]),
    "bower-manuscript": dict(remove=[r"Fol\.\s*\d+[rv]?\s*:\s*"]),
    "fragments-of-prajJApAramitA-texts": dict(remove=[r"\s+fol\.\s*\d+[ab]?(?=\))"]),
    "vajracchedikA-prajJApAramitA-frag": dict(remove=[r"[;,]?\s*folio [\drv\-]+"]),
    "chandoviciti": dict(remove=[r"\bfol\.\s*\d+[rv]\d*"]),
    "vasudhArAdhAraNI-gilgit": dict(remove=[r"\[?GBM \d+\s*\(fol\.\s*\(?\d+\)?[rv]\)\s*\d*\]?"]),
    "mahAmaNivipulavimAnavizvasupratiSThitaguhyaparamarahasyakalparAjadhAraNI":
        dict(remove=[r"GBM \d+\s*\(fol\.\s*\d+[rv]\)"]),
    "timirodghATana": dict(remove=[r"\[\\*fol\.\s*\d+[rv]\]"]),
    "ratnAkarazAnti-sAratama": dict(remove=[r"\[\d+[ab]\]"]),
    "bhikSuNIvinaya": dict(remove=[r"\[\d+[ab]\]", r"Fol\.\s*\d+[ab]\s+"]),
    "stUpalakSaNakArikAvivecana": dict(remove=[r"\[\d+[ab]\]"]),
    "sucaritamizra-mImAMsAzlokavArttika": dict(remove=[r"\[\d+[ab]\]"]),
    "vasubandhu-abhidharmakozabhASya": dict(remove=[r"\[?\d{5}-\d{5}\]"]),
    "gautama-nyAyasUtra-comm2": dict(remove=[r"^\d+\s*/\s*\d+$"]),
    "avadAnazataka": dict(remove=[r"^-{3,}\s*Vaidya, p\. ?\d+\s*-{3,}"]),
    "jiva-gosvami-satsamdarbha": dict(remove=[r"\(page \d+\)"]),
    "yazomitra-sphuTArthA-abhidharmakozavyAkhyA": dict(remove=[r"\[[Tt]ib\.? ?\d+[ab]?\]"]),
    "pratyakSalakSaNa-of-the-tarkarahasya": dict(remove=[r"\[(?:M\d+[ab]|Sh\d+)(?:,\s*(?:M\d+[ab]|Sh\d+))*\]"]),
    "tarkarahasya": dict(remove=[r"\[P\d+[AB]/\d+\]"]),
    "jayatIrtha-nyAyasudhA": dict(remove=[r"\[JOSHI-\d+\]"]),
    "bhAskara-bhagavadAzayAnusaraNabhAsya": dict(remove=[r"^p\.\s*\d+$"]),
    "agnipurANa": dict(remove=[r"^:p\s*\d+$"], sub=[(r"(?<=[^\W\d_])(?=AP_\d)", " ")]),
    **{name: dict(remove=[r"MSV II \d+\)\s*\(\d+[rv]\d* = GBM [\d.]+\)?"]) for name in ("kozAmbakavastu", "pArivAsikavastu")},
}



def removes(*patterns):
    return dict(remove=list(patterns))


def characters(*pairs):
    return dict(chars=list(pairs))


# Further page, folio and siglum references.
REFERENCES = {
    "ratnamAlAvadAna": pg(r"Rm \d+"),
    "guNakAraNDavyUhasUtra": pg(r"Gkv \d+"),
    "bodhisattvabhUmi": pg(r"Dutt \d+"),
    "mahAvadAnasUtra": pg(r"MAV \d+"),
    "nAgArjuna-vigrahavyAvartanI": pg(r"Vv \d+"),
    "stUpalakSaNakArikAvivecana": removes(r"Slkv p\. ?\d+"),
    "grahamAtRkAdhAraNI": pg(r"Gmdh \d+"),
    "anityatAsUtra": pg(r"As \d+"),
    "sukhAvatIvyUhasaMkSiptamAtRkA": removes(r"\(?#(?:[^\W\d_]+, )?Vaidya \d+#\)"),
    "nairAtmyaparipRcchAmahAyAnasUtra": removes(r"\(?#(?:[^\W\d_]+, )?Vaidya \d+#\)"),
    "suvarNavarNAvadAna": removes(r"Sva Roy \d+(?:,\d+)?(?:\s*-\s*\d+(?:,\d+)?)?"),
    "dharmaskandha": removes(r"DhskM \d+[rv]\d+\.?"),
    "tarkarahasya": removes(r"\[P ?\d?[AB](?:[/ ]\d+)*\]"),
    "aSTAdazasAhasrikA-prajJApAramitA55-82": dict(drop=[r"\[f\.\s*[\dlO]+\s*[abAB]?\??\]\s*"]),
    "zatasAhasrikA-prajJApAramitA-2": removes(r"\[K\.[^\]]*\]"),
    "haribhaTTa-jAtakamAlA1-8--11-12--19-20--22--24--26--32--35": removes(r"\(\d{1,3}[ab]\)"),
    "gopadatta-jAtakamAlA": removes(r"\(\d{1,3}[ab]\)"),
    "vasudhArAdhAraNI-gilgit": removes(r"\[?GBM \d+\s*\(fol\.\s*(?:\(\d+\)[rv]\)|\d+[rv]\)|\d+\)[rv])\s*\d*\]?"),
    "poSadhavastu": removes(r"\(\s*\d+[rv]\d* = G(?:BM|MB) [\d.]+\)?"),
    "pravAraNAvastu": removes(r"\(\s*\d+[rv]\d* = G(?:BM|MB) [\d.]+\)?"),
    "pANDulohitakavastu": removes(r"Pāṇḍ-v (?=\d+\.)"),
    "zrAvakabhUmi": removes(r"\s*\bMsG\.[^\n]*?\bCh\.\s?\d{3}[a-d]\d*"),
    # "% p.25" and "% variant] p.25": pages of the printed edition, and variant readings as "%" comments
    "gautama-nyAyasUtra-comm": dict(
        drop=[r"(?:ü@)?p\.[ \t]?\d+(?:\(\d+\))?(?: \(corr\.; \d+, ed\.\))?"], comments="inline"),
    # the text's own siglum before its section numbers
    "vimalakIrtinirdeza": removes(r"Vkn (?=\d)"),
    "nidAnasaMyukta": removes(r"NidSa (?=\d)"),
    "ekottarAgamafragments": removes(r"EĀ\.Trip (?=\d)"),
    "prAtimokSasUtra-of-the-mUlasarvAstivAdins": removes(r"\s*\(PrMoSū_Mū-Banerjee(?: \d+)?\)"),
    "prAtimokSasUtrafragments": removes(r"\(PrMoSū(?:_Mū)?-LCh\)"),
    "varSAvastu": removes(r"Var-v section: (?=\d)"),
    "dazabalasUtra-1-4": removes(r"DbSū(?=\()"),
    "upasaMpadAjJapti": removes(r"Uj (?=[IVX]+\b)"),
    "nagaropamasUtra": removes(r"NagSū (?=[IVX]+\.)"),
    "kaThinavastu": removes(r"Kaṭhina-v (?=\d)"),
    "AyuHparyantasUtra": removes(r"Āps\.? (?=\d)"),
    "rASTrapAlasUtra": removes(r"RāṣṭraP (?=\d)"),
    "vajracchedikA-prajJApAramitA-frag": removes(r"Vaj (?=\d)"),
    "adhsatpu": removes(r"AśP (?=\d)"),
    "saMghATasUtra": removes(r"SaSū (?=\d)"),
    "saMghATasUtra-alt": removes(r"SaSū(?:\(C\))? (?=\d)"),
    "vAsiSThadharmasUtra": removes(r"^Va\.(?=\d)"),
    "kauTilya-arthazAstra": dict(tail=[r"^(?P<num>\d+\.\d+\.\d+)(?P<pada>ab|cd|ef)/\.?\s*"],
                                 heads=[r"^(?P<num>\d+\.\d+\.\d+[a-z]*)/\.?\s*"], merge_tail=True,
                                 remove=[r"KAZ(?=[\d/])"]),
    "timirodghATana": dict(tail=[r"^Tim?Udgh(?P<num>\d+\.\d+)(?P<pada>ab|cd|ef):\s*"], merge_tail=True),
    "varAhamihira-bRhatsaMhitA": dict(tail=[r"^(?P<num>\d+\.\d+)(?P<pada>ab|cd|ef|[a-f])(?:/\.?\s*|\s+|(?=\[))"],
                                      merge_tail=True),
    "sUryasiddhAnta": dict(tail=[r"^(?P<num>\d+\.\d+)(?P<pada>[a-f]):\s*"], merge_tail=True),
    "vAtsyAyana-kAmasUtra-ednirnaya": dict(tail=[r"^(?P<num>\d+\.\d+\.\d+)(?P<pada>[a-z])/\.?\s*"],
                                           heads=[r"^(?P<num>\d+\.\d+\.\d+)/\.?\s*"], merge_tail=True),
}

# GRETIL's further files (other versions and parts)
REFERENCES.update({
    "sukhAvatIvyUha": removes(r"(?<![\w\-])P\d{1,2}(?!\w)"),  # 67 page numbers, in order
    "sukhAvatIvyUhavistaramAtRkA": dict(sub=[(r"Sukhv_vs_(?=\d)", "")], page=[r"Vaidya \d+"]),
    "dharmakIrti-vAdanyAya-alt": pg(r"Vn \d+"),
    "dharmakIrti-nyAyabinduprakaraNakArikA": dict(heads=[r"^(?P<num>\d/\d+)\s+"]),
    # one source paragraph for every printed line
    "zAntideva-zikSAsamuccaya-alt": dict(mode="printed-lines",
                                         remove=[r"\[ (?:Bendall ed p|Cambridge MS f)\d+[ab]? ?---> ?\]"]),
})

# Wrapped lines of prose that the source tags as verse lines.
WRAPPED = [
    "abhisamAcArikadharma", "smaller-sukhAvatIvyUha", "jiva-gosvami-satsamdarbha",
    "bhAskara-bhagavadAzayAnusaraNabhAsya", "kuDaka-samanvayadiz", "rAdhAkRSNadAsagosvAmin-sAdhanadIpikA",
    "AryabhaTa-AryabhaTIya-comm", "agnipurANa", "brahmasaMhitA-5-comm",
]

# What GRETIL's Suvarṇaprabhāsa has in chapters 20 and 21 where a j is missing, and the reading restored.
SUVARNA_J = [
    ('kṛtāñ alibhūtāni', 'kṛtāñjalibhūtāni'),
    ('inatyaktakāya', 'jinatyaktakāya'),
    ('suvicitravyañ anavicitritāṅga', 'suvicitravyañjanavicitritāṅga'),
    ('suvirā itaṃ', 'suvirājitaṃ'),
    ('gar itameghaghoṣam', 'garjitameghaghoṣam'),
    ('mayūrakalaviṅkarutasvarā itam', 'mayūrakalaviṅkarutasvarājitam'),
    ('suvimalate asuprabhaṃ', 'suvimalatejasuprabhaṃ'),
    ('śatalakṣaṇasamalaṃkṛtaṃ inam', 'śatalakṣaṇasamalaṃkṛtaṃ jinam'),
    ('suvimalasunirmalasāgaraṃ inaṃ', 'suvimalasunirmalasāgaraṃ jinaṃ'),
    ('sumerusarvasugaṇācitaṃ inam', 'sumerusarvasugaṇācitaṃ jinam'),
    ('paramārthasya sudeśakaṃ inaṃ', 'paramārthasya sudeśakaṃ jinaṃ'),
    ('dakṣiṃṇa ānu', 'dakṣiṃṇa jānu'),
    ('bhagavāṃstenāñ aliṃ', 'bhagavāṃstenāñjaliṃ'),
    ('anekaraśmi valanākulaprabhaṃ', 'anekaraśmijvalanākulaprabhaṃ'),
    ('va ramivendraparvatān', 'vajramivendraparvatān'),
    ('ātaptarūpa anakāntarūpa', 'ātaptarūpa janakāntarūpa'),
    ('vira o virā ase', 'virajo virājase'),
    ('vicitrapūrṇairanuvyañ anārcitaṃ', 'vicitrapūrṇairanuvyañjanārcitaṃ'),
    ('virā ase', 'virājase'),
    ('yatho valaṃ', 'yathojjvalaṃ'),
    ('virā ate', 'virājate'),
    ('sadrā ahaṃsairiva', 'sadrājahaṃsairiva'),
    ('suvarṇaprabhāsottamasūtrendrarā e', 'suvarṇaprabhāsottamasūtrendrarāje'),
    ('śrīsuvarṇaprabhāsottamasūtrendrarā e', 'śrīsuvarṇaprabhāsottamasūtrendrarāje'),
    ('buddhamanakṣate asaṃ', 'buddhamanakṣatejasaṃ'),
    ('vira ā samādhiḥ', 'virajā samādhiḥ'),
    ('inabuddhagocare', 'jinabuddhagocare'),
    ('na ātu vidyate', 'na jātu vidyate'),
    ('ca ina smarāmi', 'ca jina smarāmi'),
    ('inasya', 'jinasya'),
    ('dharaṇīṣu ānu', 'dharaṇīṣu jānu'),
    ('pra valito', 'prajvalito'),
    ('trātā agadeva', 'trātā jagadeva'),
]

# An old encoding's characters that were not converted, each read from its context.
DASHES = [(r"(?<=\d)Ō(?=\d)", "–"), ("Ō", "—")]
APOSTROPHE = ("æ", "'")
LONG_U = (r"(?<=[^\W\d_])”(?=[^\W\d_])", "ū")
CHARACTERS = {
    "zAntarakSita-tattvasaMgraha": characters((r"”(?= ?[^\W\d_])", "√")),
    "candrakIrti-prasannapada": characters(("Ōṣ", "ī")),
    "kauTilya-arthazAstra": characters((r"KAZ[OUYu](?=\d)", "KAZ0")),
    **{name: characters(*DASHES) for name in (
        "bower-manuscript", "bhikSukarmavAkya", "mahAvastu-avAdana", "gopadatta-jAtakamAlA", "carmavastu",
        "vasudhArAdhAraNI-gilgit", "vimalakIrtinirdeza", "kozAmbakavastu", "larger-prajJApAramitA", "pravAraNAvastu",
        "pANDulohitakavastu", "prAtimokSasUtra-of-the-lokottaravAdimahAsaGghika", "poSadhavastu", "pravrajyAvastu")},
    **{name: characters(("ġy", "jñ"), ("(?<=u)ġ(?=kh)", "ḥ"), ("(?<=a)ġ(?=r)", "g")) for name in (
        "kamalazIla-madhyamakAloka", "pramANavArttika")},
    "guNakAraNDavyUhasUtra": characters(("ġy", "jñ"), ("(?<=u)ġ(?=kh)", "ḥ"), ("[\uf148\uf157]", "")),
    "dazabhUmikasUtra": characters(("[\uf148\uf157]", "")),
    "vimalakIrtinirdezasUtra": characters(("[\uf148\uf157]", "")),
    "buddhaghoSa-siddhArthacaritrakAvya": characters(("æ", "“"), ("Æ", "”")),
    "jiva-gosvami-satsamdarbha": characters(("yācæā", "yācñā"), APOSTROPHE, LONG_U),
    "bhagavadgItA-4comm": characters(APOSTROPHE, LONG_U),
    **{name: characters(LONG_U) for name in (
        "rAdhAkRSNadAsagosvAmin-sAdhanadIpikA", "rUpagosvAmin-laghubhAgavatAmRta")},
    **{name: characters(APOSTROPHE) for name in (
        "jIvagosvAmin-gopAlacampUp1-33u1-3u5-6u29", "rUpagosvAmin-ujjvalanIlamaNi",
        "gopAlabhaTTa-haribhaktivilAsa-1-11", "raghunAthadAsagosvAmin-muktAcarita", "siMhabhUpAla-rasArNavasudhAkara",
        "viSNuzarman-paJcatantra", "nArAyaNa-hitopadeza")},
    "vAgbhaTa-aSTAGgahRdayasUtra": characters(("ō\u0303", "l\u0310"), (r"”(?=ā)", "Ś")),
    "govindabhagavatpAda-rasahRdayatantra-comm": characters((r"Ō(?=nderung)", "Ä")),
    # verse 28 ends "akhilaṃ yagat"; DSBC's Lokātītastava and GRETIL's "108 Buddhist stotras" read "jagat" there
    "nAgArjuna-lokAtItastava": characters((r"(?<![^\W\d_])yagat(?![^\W\d_])", "jagat")),
    # avadāna 33: GRETIL's Śārdūlakarṇāvadāna reads "bahvṛcānām ete" in the same passage
    "divyAvadAna": characters((r"ba ṛ\?\?\? cānāmete", "bahvṛcānāmete")),
    "ratnamAlAvadAna": characters((r"XXXIṃ(?= Kṣemāvadāna)", "XXXIII")),
    # ō in Japanese names, written ḥ
    # (Idykutšari: Pischel's article of 1904, where the same damaged sign stands for š)
    "saMyuktAgama-966-972-according-to-the-chinese-canon": characters(
        ("Kyḥto", "Kyōto"), ("Zḥagongyḥ", "Zōagongyō"), ("Gedḥsḥḥ", "Gedōsōō"), ("Idykutḥari", "Idykutšari")),
    "gopadatta-jAtakamAlA": characters(("Bukkyḥ", "Bukkyō"), ("Kiyḥ", "Kiyō")),
    "maitreyavyAkaraNa": characters(("Kḥtatsu", "Kōtatsu"), ("Bukkyḥ", "Bukkyō")),
    "fragments-of-prajJApAramitA-texts": characters(
        (r"Shūkyḥkai", "Shūkyōkai"), (r"Shḥgo", "Shōgo"), (r"Bukkyḥ", "Bukkyō"), (r"Tḥkai", "Tōkai"),
        (r"Kiyḥ", "Kiyō"), (r"(?<=Shin'ichir)ḥ", "ō")),
    # chapters 20 and 21 lack every j (checked against the DSBC text of the same chapters)
    "suvarNaprabhAsasUtra": characters(*[(rf"(?<![^\W\d_]){re.escape(a)}", b) for a, b in SUVARNA_J]),
}

# Markup typed into the text.
TEX = [
    "amaru-amaruzataka", "abhinavagupta-mAlinIzlokavArttika", "bhAmaha-kAvyAlaMkAra", "bhallaTa-bhallaTazataka",
    "cakrapANinAtha-bhAvopahArastotra", "kiraNatantra1-6", "mRgendrAgama", "padmagupta-navasAhasAGkacarita",
    "parAtriMzikA-comm", "ruyyaka-sahRdayalIlA", "svacchandatantra", "timirodghATana",
    "utpaladeva-IzvarapratyabhijJAkArikA-with-vRtti", "utpaladeva-zivastotrAvali", "varAhamihira-yogayAtrA-edpingree",
]
REMARKS = [  # "@ … @@"
    "anityatAsUtra", "mArIcInAmadhAraNI", "mahAsaMnipAtaratnaketudhAraNIsUtra", "pAMzupradAna-avadAna",
    "dramatic-fragments-buddhist", "chandoviciti",
]
CONVERTER_MESSAGE = r"IN REE NICHT ZULÄSSIGE ZEICHEN:(?:\s*(?:-\s*)?\S+ #\d+)*"
MARKUP = {
    **{name: dict(comments="inline") for name in ("mRgendrAgama", "parAtriMzikA-comm", "timirodghATana")},
    "ajitasenavyAkaraNa": dict(chars=[(r"[$&%][ \t]*", "\ue304")]),  # pāda markers
    "mAdhva-mahAbhAratatAtparyanirNaya": dict(mode="stanza"),
    **{name: dict(drop=[CONVERTER_MESSAGE]) for name in (
        "chAndogyopaniSad-comm", "kUrmapurANa", "vAmanapurANa1-69")},
    "azvaghoSa-buddhacarita": dict(bhela=True),
    # GRETIL's own headers read "autoentary": "-comm" was lost from "auto-commentary" (see their catalogue titles).
    "vimalamitra-abhidharmadIpa-comm": dict(title="Abhidharmadīpa with auto(?)-commentary Vibhāṣāprabhāvṛtti"),
    "jagannAtha-prANAbharaNa-comm": dict(title="Prāṇābharaṇa with auto-commentary"),
    "annaMbhaTTa-tarkasaMgraha-comm": dict(
        title="Tarkasaṃgraha with auto-commentary (Dīpikā), Nīlakaṇṭha's Dīpikāprakāśikā and Bālapriyā"),
}

# Page and folio references recognised in every text.
GENERIC_REMOVE = [
    r"\[(?:Page|page|PAGE|p\.|pp\.|f\.|fol\.|Fol\.|folio)\s*[\dIVXivx]+[abrv]?\d?(?:\s*[.,\-]\s*\d+[abrv]?)?\.?\]",
    r"[(\[]\d{1,3}[rv]\d{0,2}[)\]]",
    r"(?<![\w/])/\d{1,3}[rv]\d{0,2}/(?![\w/])",
    r"\(\d{1,3}[ab]\d{1,2}\)",
    r"\[p\.\s*\d+\s*-\s*\]",
    r"^(?:recto|verso|Recto|Verso)\s*:?$",
    r"<!--\s*page \d+\s*-->",
]


def profile_for(file_id: str) -> Profile:
    key = file_id[3:] if file_id.startswith("sa_") else file_id
    spec = dict(PROFILES.get(key, {}))
    for table in (MORE, REFERENCES, CHARACTERS, MARKUP):
        for name, values in table.get(key, {}).items():
            spec[name] = spec.get(name, []) + values if isinstance(values, list) else values
    for name, wanted in (("wrapped", WRAPPED), ("tex", TEX), ("at_notes", REMARKS)):
        if key in wanted:
            spec[name] = True
    spec["drop"] = spec.get("drop", []) + [r"%{4,}"]  # separator lines
    spec["page"] = spec.get("page", []) + [r"(?:[^\W\d_]+, )?Vaidya,? \d+"]
    prof = Profile(key, **spec)
    prof.own = OWN.get(key, "").split()
    for sig in PAGED.get(key, "").split():
        prof.page.append(re.escape(sig) + r"[_ ]?\d+(?:v\d+|r\d+)?")
    return prof
