# Accuracy test

This folder holds the tools to measure how often the app gets urgency wrong. **No result exists yet.** It needs labels from two doctors.

## What a result can and cannot show

- The 60 cases are made up: 20 situations, each in English, Hindi and Marathi.
- They were written by the developer with Claude Code, which also wrote the rules. The rules will probably do better on these cases than on real patients. Cases written by someone else would be a stronger test.
- 20 situations is small. With 9 emergency situations and no misses at all, the 95% interval still reaches about 30%.
- It is not clinical validation.

## Steps

1. Check the Hindi and Marathi in `cases.csv`, and edit it if needed. The case mix is 9 emergency, 5 soon, 6 minor.
2. Freeze the cases. This records their fingerprint in `cases.sha256` and remakes the blank sheets. Commit both.

   ```bash
   python evaluation/run.py freeze
   ```

3. Send each doctor `doctor_instructions.md` and their own file from `blank_sheets/`. Send nothing else. Do not show them the app's answers.
4. Save the filled sheets as `evaluation/labels/doctor1.csv` and `evaluation/labels/doctor2.csv`.
5. Start Ollama with the model installed, then run:

   ```bash
   python evaluation/run.py run
   ```

6. Read `evaluation/results/report.md`.

**Do not** try the cases in the app before both sheets are in. **Do not** change the cases after freezing, or tune the rules on them after seeing a result. `run.py` refuses to run without a frozen case file and two complete sheets, and refuses sheets made from an earlier version of the cases.

## What is compared

| Setup | What runs |
|---|---|
| AI model alone | Gemma with the app's prompt. Its own urgency label |
| Rules alone | The app's consultation endpoint with the model switched off |
| Both together | The app's consultation endpoint as normally used |

The model is asked once per case and both model setups use that reply. The app's `high`, `medium`, `low` count as `emergency`, `soon`, `minor`. The separate emergency screen uses rules only and is not measured here.

## How the scores are worked out

- **Reference:** where the two doctors differ, the more urgent level counts. A second table keeps only the cases where they agree.
- **Missed emergency:** the reference is `emergency` and the answer is anything else, including no answer. Every one is listed.
- **False alarm:** the reference is `soon` or `minor` and the answer is `emergency`.
- **Agreement:** Cohen's kappa between the two doctors.
- **95% intervals:** the three language versions of a situation are not independent. Rates use a Wilson interval that counts situations, not cases, which errs on the wide side. Kappa uses a bootstrap that redraws whole situations. When the doctors agree on everything it cannot show any uncertainty.

## File formats

All files are UTF-8 CSV. The online project can use the same case file and label files.

**`cases.csv`**

| Column | Meaning |
|---|---|
| `case_id` | Unique, such as `C01` |
| `situation_id` | Same for the three language versions, such as `T01` |
| `language` | `en`, `hi` or `mr` |
| `text` | What the patient or family types |
| `written_as` | The level the writer intended. It is **not** used for scoring |
| `status` | Who wrote and checked the case |

**Label sheets** have `case_id`, `text`, `level`, `comment`. `level` is `emergency`, `soon` or `minor`. The first row has `case_id` = `about_you`, holds `yes` or `no` (related to the developer) in `level`, and carries the sheet version in `text`.

**`cases.sha256`** is a fingerprint of the case contents, not of the file bytes, so changing line endings does not alter it.
