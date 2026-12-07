# Federal land rules

The files below show what was saved for this read. Repeating it requires the original inputs.

The model read park compendia, Forest Service orders, refuge rules, Bureau of Land Management notices and Army Corps regulations to see how local restrictions relate to federal rules.

| Field | Record |
| --- | --- |
| Date | 2026-12-01 |
| Model | GPT-6.2-Sol |
| Items read | 71,591 entries across 1,495 packets |
| Used for | Readings of federal land rules |

- [Bureau of Land Management prompt](prompt_one.txt) has SHA-256 `3dcba4e4b98c41510ab8282a8bd1e712eaae85ae6e217002aba52de16b2e7da0` here and `0d2d930eff465d65144ecebd3cb293cf9ebf41187ad188649153bd8a041a5069` in the original.
- [Army Corps prompt](prompt_two.txt) has SHA-256 `24963aac7c94f3b3509c9ad51948a8e9fc832467bd736a69f6351f4c39156ab5` here and `6fd68c107355440e2ac038c9655f0fbb5c9f108c699bf847311f584b8f0dc431` in the original.
- [Forest Service prompt](prompt_three.txt) has SHA-256 `4a9dce91fe4c2ee5e0508a48575310c8c60d68d097fc8daad4b56843941461ef` here and `be57b41f69feb2d3303da2942c3edca72203f91daf9e5e6cab494c1ec15347a5` in the original.
- [Refuge pages prompt](prompt_four.txt) has SHA-256 `9f6ad186dd97f3253dee026aa2afaed6cf4a69f538816ddae93b4fa81eb293b7` here and `5348ae6b54ff10b9e56b6d25ee20dff1c6278e2b87b2f85c03afd196f83494d5` in the original.
- [National Park Service prompt](prompt_five.txt) has SHA-256 `31a896efb2415b447cc40d82e38214c7df6bc32f8fa022598c61a6109173cf61` here and `9566a930ec70c8bffb8f5169bc1c03e681063154d9aa7585eefd55f4ae2bc29b` in the original.
- [Refuge regulations prompt](prompt_six.txt) has SHA-256 `ceee41a07293eef0051c0565b25f73fd81631f66478c9d90f13e9997e7cddd98` here and `11e0f0e66f9541348d825aaf9329f7895ba2ad1b8e58befb9f43242a07cddd43` in the original.
- [See how the material was packed](pack_builder_one.py). Original file SHA-256 wasn’t recorded. Published copy SHA-256 `63af1f00fe8b83f252c0b480de2576c028412bb727fa7beb558cdc7a478cb446`. The published script takes local inputs. Its original checksum is unavailable for an exact rerun.
- [See how the material was packed](pack_builder_two.py). Original file SHA-256 wasn’t recorded. Published copy SHA-256 `6d8a2410e022aa2203f1a731cbe07f2a66869792af8731f5efdd44aabee1e3cd`. The published script takes local inputs. Its original checksum is unavailable for an exact rerun.
- [Review grading evidence](grading_a.json).
- [Review grading evidence](grading_b.json).

The blinded grade used 256 examples. The recorded weighted precision for rules that added new conduct was 90.9% overall. The refuge page portion was below its own threshold.

The download identifies this read as `federal-land-rules-2026-12-01`.

## Repeating the read

The input list gives the entry IDs in each packet. Rebuilding the packets requires the source text extracts and earlier packets, plus rules node attributes (`nodes.attrs`) for headings and ordering. The released rules database omits those attributes. The saved grades cover the sample.

- [Packet and entry list](input_entries.csv)
