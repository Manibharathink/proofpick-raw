# ProofPick RAW

**[Download the offline ZIP](https://github.com/Manibharathink/proofpick-raw/releases/download/v1.0.0/proofpick-raw-v1.0.0.zip)** · [Share feedback](https://github.com/Manibharathink/proofpick-raw/issues)

Turn a client's JPEG shortlist into a verified folder of camera originals and XMP edits. Runs locally with **Python 3.10+** and the standard library.

Two photographers can both come home with `DSC_0042`. A filename search might give the editor both frames or silently pick one. ProofPick shows the conflicting paths and waits for a decision before copying anything. The receiving editor can check the handoff without access to the original cards.

**[தமிழில் தொடங்க](#tamil)** · [Single-file CLI](proofpick.py) · [Contributing](CONTRIBUTING.md)

## Try a two-camera job

Save `proofpick.py` in a writable folder and open a terminal there. Use `py -3` on Windows or `python3` on macOS and Linux if that is how you launch Python. No installation or network connection is needed once you have Python and the script. For a visual walkthrough, open `index.html` from the extracted full package. It uses only the sample below.

Run these lines **one at a time**. The first plan deliberately reports a conflict and exits with code 1.

```sh
python proofpick.py demo practice
python proofpick.py plan practice/cards practice/review.txt
```

The sample contains tiny text stand-ins for photos and edits. Its picks are `DSC_0042.jpg, மாலை_07.jpg, மாலை_07.JPG`. The first name could be `A/DSC_0042.ARW` or `B/DSC_0042.NEF`. The last two refer to a single frame.

Suppose the client confirms camera A. The included `approved.txt` qualifies the first pick as `A/DSC_0042.jpg`.

```sh
python proofpick.py pack practice/cards practice/approved.txt handoff
python proofpick.py verify handoff
```

Expected summary and verification

```text
2 RAW | 1 XMP | 1 repeated | 0 unresolved | 78 bytes
VERIFIED  3 files match manifest.json.
```

Send the entire `handoff` folder. It contains the following files.

```text
manifest.json
photos/A/DSC_0042.ARW
photos/A/DSC_0042.xmp
photos/B/மாலை_07.CR3
```

To try camera B, pack `practice/approved-b.txt` to a **different** destination. Expect 2 RAWs and no sidecar. Try changing a byte in a **practice copy** and run `verify` again. It will identify the changed file.

## Use a real shortlist

1. Work from backed-up, fully local folders. Pause edits and sync during copying. Check that your proof filenames preserve the original stems.
2. Provide a UTF-8 text file, a headerless CSV, or a directory containing only the selected proofs. Use a new destination outside both inputs. Its parent must already exist.
3. Review the plan. Correct every `CHECK` line in the list, then run `pack`. Only deliver a pack that finishes with `VERIFIED`. Run `verify` again after moving it.

For example, if the gallery exports `IMG_6120-web.jpg` from `IMG_6120.CR3`, remove the exact, case-sensitive suffix during matching.

```sh
python proofpick.py plan "Original cards" "Selected proofs" --suffix=-web
python proofpick.py pack "Original cards" "Selected proofs" "Edit 01" --suffix=-web
python proofpick.py verify "Edit 01"
```

| Input in the list | Matching rule |
| --- | --- |
| `DSC_0042.JPG` or `DSC_0042` | Search all cards by full stem, ignoring case and normalizing Unicode. No partial number searches. |
| `Card-B/DSC_0042.jpg` | Match only in that folder. Use the original folder spelling. Both slash styles work in lists. |
| `./DSC_0042.jpg` | Search the originals root only. |
| `Card-B/DSC_0042.NEF` | Also require the RAW extension. An explicit RAW name bypasses suffix removal. |

- Use one pick per line or separate picks with commas. Quote names containing commas as CSV fields. Blank cells are ignored. There is no header or comments syntax.
- In a proof folder, loose files search all cards. Nested folders must mirror the card layout. Recognized proofs include JPEG, PNG, TIFF, WebP, AVIF, HEIC and HEIF. Other files in that folder are ignored.
- RAW types include ARW, CR2, CR3, DNG, NEF, RAF, ORF and RW2. See `RAW` in [the script](proofpick.py) for the complete list. The script matches names and copies bytes. It cannot identify renamed frames by appearance, decode RAWs or detect an already damaged original.
- It includes adjacent `frame.xmp` and `frame.ARW.xmp` when present. Conflicting or empty files block packing. Lightroom catalogs, previews and unrelated files stay behind.
- The copy follows pick order in the manifest, preserves card subfolders and copies each selected source once. Review `SKIP link` notices. Links below input roots are ignored. Use stable, trusted folders.

## Verification and privacy

ProofPick reads the selected originals, writes new files, then reads back every copy and compares its SHA-256 digest. The manifest stores only relative paths, sizes and digests. Verification checks files under `photos/`, including unexpected files. It ignores unrelated items outside that subtree. Keep the original manifest safe. These checks detect transfer damage and cannot authenticate a replaced manifest.

If a transfer fails, leave the incomplete folder out of delivery. Check free space and file access, and retry with a fresh destination. Never use a folder marked `INCOMPLETE.txt`. Existing destinations are refused. Keep your backups.

There is no telemetry or upload. Names appear in terminal output. Photos and XMP files retain their metadata, which can include location and personal details. Share packs only with the intended recipient.

Exit codes are 0 for success, 1 for a blocked plan, copy or verification failure, 2 for command syntax, and 130 for a keyboard interruption.

<a id="tamil"></a>
## தமிழில் தொடங்க

வாடிக்கையாளர் தேர்ந்தெடுத்த JPEG படங்களுக்குரிய RAW கோப்புகளையும் XMP திருத்தங்களையும் தனி folder-ல் நகலெடுக்கலாம். ஒரே பெயர் இரண்டு கேமராக்களில் இருந்தால் எந்தப் படம் என்று உறுதி செய்யும் வரை நகலெடுக்காது.

1. Python 3.10 அல்லது அதற்கு மேற்பட்ட பதிப்பு தேவை. ZIP கோப்பைப் பிரித்து, `proofpick.py` உள்ள folder-ல் Terminal திறக்கவும். Windows-ல் தேவையெனில் `python` என்பதற்குப் பதிலாக `py -3` பயன்படுத்தவும்.
2. `python proofpick.py demo practice` மாதிரிக் கோப்புகளை உருவாக்கும். இவை உண்மையான படங்கள் அல்ல.
3. `python proofpick.py plan practice/cards practice/review.txt` என்று இயக்கவும். `DSC_0042.jpg` இரண்டு கேமராக்களிலும் இருப்பதால் `CHECK` வரும். இது எதிர்பார்த்த முடிவு.
4. A கேமரா படத்தைத் தேர்ந்தெடுக்க மாதிரிப் பட்டியலில் `A/DSC_0042.jpg` என்று குறிப்பிட்டுள்ளோம். `python proofpick.py pack practice/cards practice/approved.txt handoff` என்று இயக்கவும்.
5. `python proofpick.py verify handoff` என்று இயக்கினால் மூன்று கோப்புகள் சரிபார்க்கப்படும். முழு `handoff` folder-ஐயும் எடிட்டரிடம் கொடுக்கவும். அவர் பெற்ற பிறகும் இதே கட்டளையை இயக்கிச் சரிபார்க்கலாம்.

உங்கள் படங்களுக்கு முதலில் காப்புப் பிரதி வைத்துக்கொள்ளுங்கள். தேர்வு செய்த படங்களின் பெயர்களை UTF-8 கோப்பில் வரிக்கு ஒன்றாக எழுதுங்கள். `plan` முடிவைப் பார்த்த பிறகே புதிய folder பெயருடன் `pack` செய்யுங்கள். `INCOMPLETE.txt` இருந்தால் அந்த folder-ஐ அனுப்ப வேண்டாம்.

## Development

Run `python -m unittest -v` for the CLI suite. The optional walkthrough check is described in [CONTRIBUTING.md](CONTRIBUTING.md).

MIT licensed. See [LICENSE](LICENSE).

<!-- Project origin: Manibharathink/proofpick-raw • 2026-12-27 India -->
