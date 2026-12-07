# Additional park signatures

The saved results show how the follow-up did on three park cases an independent reader also checked.

The model looked for government signatures in other records for park units whose first document gave no answer.

| Field | Record |
| --- | --- |
| Date | 2026-11-30 |
| Model | GPT-6.2-Sol |
| Items read | Additional documents for 124 park cases |
| Used for | Names and titles of government signers |

- [Read the prompt](prompt.txt). The original checksum is `c63daa4b3681c0ab76e7c7dde6b46f56c12d5f35bb5615b744b4e73c92700161` and this copy’s SHA-256 is `c63daa4b3681c0ab76e7c7dde6b46f56c12d5f35bb5615b744b4e73c92700161`. The copies match byte for byte.
- [See how the material was packed](pack_builder_one.py). Original file SHA-256 wasn’t recorded. Published copy SHA-256 `bd7255dced834a205c8f25a130f88f2400cad5561822f61b998258905f2de4e3`. The published script takes local inputs. Repeating the read needs the original selected documents and excerpts.
- [See how the material was packed](pack_builder_two.py). Original file SHA-256 wasn’t recorded. Published copy SHA-256 `1770fcfcc2573881d59627e340723f6a2aa5a141d3bc60538e49be94e6aac00d`. The published script takes local inputs. Repeating the read needs the original selected documents and excerpts.
- [Review the three cases and their results](followup_results.csv) (published SHA-256 `739e2ff8a04f5a3fdcf6082c983637a96f4425264be671526610971001b57853`). The results omit names and give the recorded outcomes for the three cases.

The download identifies this read as `rule-signers-park-other-files-2026-11-30`.

## Repeating the read

The independent review covered 20 park documents. Three were also included in the follow-up, which looked through other records for the same parks. The model gave no signer for all three. The independent reader found a signer in one case’s original document. That document wasn’t among the supplementary records the follow-up searched. The results identify the cases and leave out the names. Rebuilding the packets requires the original park documents, the selected document list and the text used to prepare the excerpts.
