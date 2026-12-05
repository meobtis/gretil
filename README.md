# GRETIL Sanskrit texts: scraper and Markdown converter

A deterministic toolkit to crawl, scrape and convert the Sanskrit texts of [GRETIL (Göttingen Register of Electronic Texts in
Indian Languages)](https://gretil.sub.uni-goettingen.de/gretil.html) into structured Markdown, built with Python and run with
[`uv`](https://docs.astral.sh/uv/). The converted texts are the source for the GRETIL texts in
[MEOBTIS](https://meobtis.github.io), an index of Buddhist texts in Sanskrit, alongside
[meobtis/dsbc](https://github.com/meobtis/dsbc) and [meobtis/sarit](https://github.com/meobtis/sarit).

## 1. What is in this repository

This repository holds Sanskrit texts of GRETIL, not only the Buddhist ones: every Sanskrit file that GRETIL's index links
to and its server serves.
[`data/manifest.json`](data/manifest.json) lists **843** files that GRETIL's index links to: the first file of each entry
and **62** further ones (further parts, recensions and versions, marked `further_file`; for example *Mahābhārata* 2-18
and *Śatapatha-Brāhmaṇa* 2-11, 13 and 14). **825** of them are converted, into **826** Markdown files (one source file
holds two sūtras): 781 from TEI XML and 44 from the older HTML format. **17** are linked on GRETIL's index page, but its
server did not have the files (404); they are recorded in [`data/unavailable.json`](data/unavailable.json) and listed at
the end of this README. One file, `mahabharata.htm`, is a page of frames and a script without any text, and gets no
Markdown file. Some further files are indexes of verse quarters (for the *Harivaṃśa*, the *Gorakṣaśataka* and the
*Mṛgendrāgama*) or another version of a text that is also here (for example the accented *Atharvaveda*, the plain-text
*Maitrāyaṇī Saṃhitā* and older editions of several Buddhist works).

Each text says in its front matter whether it is Buddhist (`buddhist: true` or `false`), so that a website or tool can
choose what to show. **MEOBTIS lists only the Buddhist texts.** The flag follows GRETIL's own classification: `true` for
the two sections *Religious Literature / Buddhist* (228 texts) and *Philosophy / Buddhist* (130), and `false` for
everything else. GRETIL files a few Buddhist works under other sections, for example Aśvaghoṣa's *Buddhacarita* and
*Saundarananda* under *Poetry / Kāvya*; they are `buddhist: false` here, and a website that wants them can add them.

What is not here: GRETIL's other languages (Pali, Prakrit, Hindi, Marathi, Tamil and other Dravidian languages, Old Javanese,
Tibetan), its secondary resources (dictionaries and the like), and two excerpts from its Old Javanese section that it lists
among the Sanskrit texts.

## 2. Layout

The folders under `texts/` follow GRETIL's own sections (language > section > subsection), so the texts are not in one flat
list. A folder with more than 60 texts (only the two Buddhist ones) is split by the first letter of the title.

```
texts/
├── CATALOG.md              every text by section, with links to the Markdown and to GRETIL
├── epics/  (28)
│   ├── mahabharata/  (25)
│   ├── ramayana/  (3)
├── later-works/  (1)
│   ├── 20th-century/  (1)
├── poetry/  (115)
│   ├── alamkara/  (27)
│   ├── chandas/  (4)
│   ├── drama/  (10)
│   ├── historical/  (2)
│   ├── kavya/  (56)
│   ├── narrative-literature/  (7)
│   ├── natya/  (2)
│   ├── subhasita/  (7)
├── purana/  (19)
├── religious-literature/  (291)
│   ├── buddhist/  (228)
│   ├── jaina/  (1)
│   ├── saiva/  (34)
│   ├── vaisnava/  (28)
├── sastra/  (310)
│   ├── arthasastra/  (1)
│   ├── astrology-astronomy-mathematics/  (13)
│   ├── ayurveda-alchemy-etc/  (20)
│   ├── dharmasastra/  (20)
│   ├── grammar/  (8)
│   ├── kamasastra/  (5)
│   ├── lexicography/  (1)
│   ├── philosophy/  (242)
├── veda/  (62)
│   ├── aranyaka/  (1)
│   ├── brahmana/  (16)
│   ├── samhita/  (9)
│   ├── upanisad/  (18)
│   ├── vedanga/  (18)
```

Each file is `texts/<section folders>/<title>.md` and begins with YAML front matter:

```yaml
title: Niṣpaṇṇayogāvali
category: Buddhist Religious Literature   # GRETIL's section (the full path for other sections)
section: Religious Literature / Buddhist
buddhist: true
script: iast                               # iast or deva: the script of most of the text
language: sa
gretil_id: sa_abhayAkaragupta-niSpaNNayogAvali
source_url: https://gretil.sub.uni-goettingen.de/gretil/corpustei/sa_abhayAkaragupta-niSpaNNayogAvali.xml
author: Abhayākaragupta                    # when the header names one
source_edition: …                          # the printed edition, when the header names one
contributors: […]                          # data entry and normalisation, from the TEI header
licence: Distributed under a Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License.
keywords: […]
```

When two texts in one folder have the same title (for example several recensions), the GRETIL id is added to each file name.

## 3. Licences

GRETIL's TEI texts state their licence in the header, recorded in the `licence` field: for 781 of the 826 files it is
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) (attribution, non-commercial, share-alike), and for one
(the *Mitākṣarā*) [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The `licence` field of the 44 texts
converted from GRETIL's older HTML format begins `GRETIL legacy reference` (they are subject to GRETIL's own terms); where
such a page states more (the *Maitrāyaṇī Saṃhitā* and the *Mahābhārata*), the field repeats it. Each file also credits the
people named in the header (`contributors`).
Please keep these, and cite the printed edition named in `source_edition`, when you reuse a text.

## 4. How it works

```mermaid
flowchart LR
    A["GRETIL index<br/>(gretil.html)"] -->|1. Index| B["data/manifest.json"]
    B -->|2. Scrape| C["data/raw/xml, data/raw/legacy<br/>(local cache)"]
    C -->|3. Convert| D["texts/<section>/…<br/>and CATALOG.md"]
```

1. **Index** (`gretil index`): reads GRETIL's index page, an outline of language > section > subsection, and lists every
   TEI XML and legacy `.htm` file that a Sanskrit entry links to, with its section path, the folder it goes in, and
   the `buddhist` flag. Cross-references, and texts that live on other sites (such as TITUS), are not texts of GRETIL's own
   and are skipped.
2. **Scrape** (`gretil scrape`): downloads the files into `data/raw/` (git-ignored), resumable, with 4 connections and a short
   pause after each download, because GRETIL is a university server. Texts that GRETIL lists but does not serve are written to
   `data/unavailable.json`; downloads that fail for another reason are reported and can be run again.
3. **Convert** (`gretil convert`): parses the TEI and the legacy HTML and writes Markdown into the folders above, as
   described under *Markdown layout* and *Conversion* below. A full conversion writes a new folder and puts it in the place of
   `texts/` only when every text has been written, so that files move when GRETIL's sections or titles change. It does not
   start if the cache lacks a file of the manifest, or if a text that is in `texts/` would be gone (`--prune` allows that,
   for a text GRETIL no longer lists).

## 5. Usage

```bash
uv sync
uv run gretil info                       # state of the manifest, the cache and texts/
uv run gretil all                        # index, scrape and convert every Sanskrit text
uv run gretil index                      # only (re)build data/manifest.json
uv run gretil scrape --concurrency 4     # only download (add --limit 10 to try it)
uv run gretil convert                    # only convert what is in data/raw/
uv run gretil convert --category buddhist   # only the two Buddhist sections (also: rlbuddh, bauddha)
```

`--category` is `sanskrit` (all, the default), `buddhist`, `rlbuddh` or `bauddha`. The manifest always lists every Sanskrit text.

## Markdown layout

The files are written to be read as they stand, in the same way in every MEOBTIS source repository:

- A title, headings for chapters and sections, one paragraph per line, and one verse line per line with a blank line
  between stanzas.
- Section and verse numbers are kept. Line numbers, printed page numbers and manuscript folio numbers are left out;
  cite from the printed edition or the source.
- Words divided at a line end are joined.
- Ordinary Markdown: signs in the text that Markdown would read as markup are escaped with a backslash.

## Conversion

```bash
uv run gretil convert        # rewrites texts/ from data/manifest.json and data/raw (no network; needs the whole cache)
                             # a full run builds a new folder beside texts/ and removes any that a killed run left
```

What is specific to this repository:

- **Reference codes.** GRETIL labels lines with codes such as `Jm_1.1` or `AP_1.001cd`. The text's own siglum and the
  quarter-verse (pāda) letters are removed and the number is kept once: at the end of its verse, in the text's own danda
  style (`// 1.1 //`), or at the start of its section. A code that refers to another text is left as it is. The sigla of
  each text are listed in [`src/gretil/sigla.py`](src/gretil/sigla.py).
- **Numbers from attributes.** Where the TEI gives a verse, paragraph or division number only as `xml:id` or `n`, it is
  written into the text or the heading.
- **Pages, folios and lines.** What each text's numbers are is decided text by text in
  [`src/gretil/profiles.py`](src/gretil/profiles.py). Manuscript transcriptions are joined into paragraphs; where a word
  breaks over two lines without a hyphen, the two parts are joined with a space.
- **Repairs to the source.** Characters damaged by an old encoding, TeX commands typed into some texts, editors' remarks
  and comments, and the variant signs of the linguistically coded *Buddhacarita* are handled by
  [`src/gretil/repairs.py`](src/gretil/repairs.py), text by text as set in `profiles.py`. Where the *Buddhacarita* source
  lacks the closing bracket of a variant, its signs are left as they stand.
- **Header corrections.** Where GRETIL's header is wrong or damaged (a title, an author, the description of the source),
  or where a reader needs to know what a file holds, [`data/corrections.json`](data/corrections.json) gives the
  correction and its evidence, by GRETIL id; notes appear in the front matter as `content_note`. It also names the source
  files that hold two works, which become a file each (`split`), and those that hold no text (`omit`). Under `marks` it
  restores editorial brackets that GRETIL's file has as the letter ḥ (Adhikaraṇavastu, Śayanāsanavastu), as DSBC's
  e-text of the same edition shows them.
- **A paragraph for every printed line** (the old version of the Śikṣāsamuccaya): the lines up to a double danda are
  one block, a stanza where their syllables show metre and otherwise a paragraph.
- **Superscripts.** Note numbers and manuscript sigla that the source marks as raised or lowered are written with
  `<sup>` and `<sub>`.
- **Footnotes.** Original spellings, variant readings, GRETIL's word-by-word analyses of verses and other notes are
  Markdown footnotes. Speaker lines are lines of their own.
- **Not reworked.** The indexes of verse quarters (the *Cumulative Pāda Index of Metric Śaiva Texts* and those of the
  *Harivaṃśa*, the *Gorakṣaśataka* and the *Mṛgendrāgama*) are indexes of reference codes and keep all of them. `texts/CATALOG.md` is a table of the texts.
- **Emphasis.** Bold and italic follow the source. Where both meet inside a word, an invisible zero-width space separates
  the two sets of asterisks.
- The shared layout rules are in [`src/gretil/readable.py`](src/gretil/readable.py), kept identical in every MEOBTIS
  source repository.

## 6. Check that nothing was lost

```bash
uv run python scripts/check_coverage.py          # all texts; or give GRETIL ids (--texts DIR checks another folder)
```

The converter records everything it takes out of a source text (references, sigla, repeated numbers) and everything it
adds from attributes (numbers, headings, footnote labels). The script converts every text again and checks that, with
those two lists, the letters and figures of the source are exactly those of the Markdown file, and that the file is what
a new conversion writes.

## 7. Texts that GRETIL lists but does not serve

- `sa_bANa-kAdambarI-1`: Bana: Kadambari, Purvabhaga [partly] (input by members of the Sansknet Project) (Poetry / Kavya)
- `sa_bAdarAyaNa-brahmasUtra1`: Badarayana: Brahmasutra, with Madhva's Bhasya and Jagannatha Tirtha's Dipika [subcomm.] (input by members of the Sansknet project) (Sastra / Philosophy / Vedanta)
- `sa_bhAgavatapurANa-10`: Bhagavata-Purana 10.29-33 with Sridhara's comm. (input by Ekkehard Lorenz) (Purana)
- `sa_bhartRhari-vAkyapadIya1-3`: Bhartrhari: Vakyapadiya 1 - 3,7 (input by Somadeva Vasudeva) (Sastra / Grammar)
- `sa_gautama-nyAyasUtra5`: Gautama: Nyayasutra 5.1 with Bhasya (input by Takuya Ono) (Sastra / Philosophy / Nyaya)
- `sa_gopathabrAhmaNa-1`: Gopatha-Brahmana 1,1.1-1,3.6 [alternative version] (input by Oliver Hellwig) (Veda / Brahmana)
- `sa_khaNDadeva-bhATTadIpikA1-3`: Khandadeva: Bhattadipika, with Sambhubhatta's Prabhavali (input by members of the Sansknet Project) (Sastra / Philosophy / Mimamsa)
- `sa_kumArila-tantravArttika-2`: Kumarila Bhatta: Tantravarttika (ad Mimamsa-Sutra 2,1.2-4) (input by Kei Kataoka) (Sastra / Philosophy / Mimamsa)
- `sa_liGgapurANa2`: Linga-Purana (input by members of the Sansknet Project) [sa_liGgapurANa2] (Purana)
- `sa_mRgendrAgama1`: Mrgendragama ( = Mrgendra-Tantra) [MrgT_1,1 - 1,7.23, with Narayanakantha's Vrtti (input by Oliver Hellwig] (Religious Literature / Saiva)
- `sa_nAgArjuna-ratnAvali1`: Nagarjuna: Ratnavali 1, 2 & 4 (input by Richard Mahoney) (Sastra / Philosophy / Buddhist)
- `sa_rAmAnuja-zrIbhASya-1`: Ramanuja: Sribhasya 1,1.3 (input by Sadanori Ishitobi) (Sastra / Philosophy / Visistadvaita-Vedanta)
- `sa_skandapurANa1-31`: Skanda-Purana (input by R. Adriaensen, H.T. Bakker and H. Isaacson) (Purana)
- `sa_vAgbhaTa-rasaratnasamuccaya-1-18`: Vagbhata: Rasaratnasamuccaya, Adhy. 1-18.29ab, with Bodhini and Tika commentaries (input by Oliver Hellwig) (Sastra / Ayurveda, alchemy etc.)
- `sa_viSNudharmottarapurANa-2`: Visnudharmottara-Purana, Adhy. 2,127: Atharvavidhikathana [ = Atharvavidhana] (input by Shilpa Sumant) (Purana)
- `sa_viSNudharmottarapurANa3`: Visnudharmottara-Purana, Adhy. 3,343-353 (input by Reinhold Grünendahl) (Purana)
- `sa_zabara-mImAMsAsUtrabhASya-1`: Sabarasvami: Mimamsasutrabhasya [Sabarabhasya] ad 1,1.1-5 (input by Somadeva Vasudeva) (Sastra / Philosophy / Mimamsa)
