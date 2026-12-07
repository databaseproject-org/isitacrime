# Federal recall answer key, December 3, 2026

The recall check looked for penalties the database missed. It drew 200 sections at random from 20,439 sections where the database found a duty and recorded no criminal penalty. The draw started with the sections sorted by identifier and used a fixed random seed, 20261123.

Two readers independently checked whether a criminal penalty reached each section. They received the regulation, linked grants of rulemaking authority and examples of criminal penalties from the same chapters of the U.S. Code. A tie-break review settled differences when the evidence supported a result. One section remained open. The published key records all 199 settled answers and the reasons on file.

| Build | Missed | Settled | Miss rate |
| --- | ---: | ---: | ---: |
| 67 | 16 | 199 | 8.04% |
| 68 | 17 | 199 | 8.54% |
| 69 | 17 | 199 | 8.54% |
| 70 | 17 | 199 | 8.54% |

The same draw was checked again for build 68. Builds 69 and 70 replayed those settled answers. Build 70’s 95% confidence interval was 5.40% to 13.25%. The check passes when the observed miss rate is at most 15%. [Detailed results](results.json)

This sample measures missed penalties among sections that met the draw criteria. It gives no estimate of how often the database assigns a penalty incorrectly. The [settled answers](answers.json), [draw order](draw.json) and [earlier answer differences](earlier_answers.json) let you review the result.

The [sorted sampling frame](sampling_frame.txt) comes from the saved rules snapshot. From the repository root, run the following command with Python and the dependencies in the [installation instructions](../../../README.md#try-the-campfire-example). It repeats the draw and checks the published scores against the settled answers.

```sh
python -m us.answer_keys.replay us/answer_keys/2026-12-03
```
