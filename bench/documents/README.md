# Document creation · Qwen4 35B

Each run asks Bird to create an editable file in an empty offline guest. There are six tasks, three independent attempts per task and three configurations. Each file has eight checks. The file must pass **all eight** to count as a success. Missing files score zero. No model judges its own work.

![Bird, three document creation strategies](results.svg)

| Configuration | XLSX | PPTX | DOCX | Passed | Rate | All 3 | Any of 3 | USD / trial | USD / pass | 70/30 index |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Standard | 6/6 | 6/6 | 5/6 | 17/18 | 94.4% | 5/6 | 6/6 | 0.001088 | 0.001152 | 100.00 |
| File check + repair | 6/6 | 6/6 | 4/6 | 16/18 | 88.9% | 5/6 | 6/6 | 0.001417 | 0.001594 | 88.93 |
| Review reminder | 6/6 | 5/6 | 4/6 | 15/18 | 83.3% | 4/6 | 6/6 | 0.001195 | 0.001434 | 89.09 |

| Configuration | Calls / trial | Tokens / trial | Model seconds / trial | Agent seconds / trial | Total USD |
|---|---:|---:|---:|---:|---:|
| Standard | 5.61 | 13444 | 10.87 | 14.08 | 0.019592 |
| File check + repair | 7.44 | 21460 | 13.98 | 17.58 | 0.025502 |
| Review reminder | 6.11 | 17096 | 12.17 | 15.59 | 0.021509 |

**Decision.** Keep the standard instructions. The general reminder costs more and did not improve this sample. Of the 54 attempts, five did not leave the required file and one presentation failed its cover and geometry checks. The receipt candidate caught both of its missing files, so they could no longer appear as successful deliveries. They still count as failures. The release checks for a missing or invalid Office package on clearly named root files and leaves the additional repair prompt behind `--delivery-checkpoints`. This particular default combination has separate unit tests and was not a fourth measured configuration.

## Protocol

* [English requests](design-tasks.json) and [French requests](design-more.json) each cover a workbook, presentation and memo. Different tasks are assigned to each language. The [rubric](rubric.md) covers native content, data, layout, and some usability properties. A structural check cannot certify beauty, reader comprehension, rasterized layout or exact page count.
* Qwen/Qwen4-35B-A3B through Pearl Research with high reasoning effort, 10 action steps and a closing response, 4,096 maximum output tokens per call, 420 s per attempt. New network-disabled Docker guest for each attempt, 1 CPU, 300 MiB memory, Python 3.13, openpyxl, python-pptx, python-docx, xlsxwriter. Append the same environment notice to every request.
* Standard and reminder were interleaved within each language. The third candidate ran afterward on the same six tasks, with the original prompt and a bounded file-specific repair opportunity. The [settings](settings.json) include the extra text and source hashes. This is an adaptive development evaluation. The third candidate is a later snapshot. We retained all trials including incomplete answers. The evaluator was kept outside the generation environment and frozen before inspecting model outputs. Scoring checks the file at the requested path after the run. A usable file can pass even if the answer hit the time or step limit.
* Provider usage reports supply input and output tokens and inference spend in USD. Failed scored trials count towards spend per solve. Timers wrap the client’s HTTP request and the agent session. Guest setup and grading are excluded. This differs from Harbor’s independent proxy and uniform price sheet. Only synthetic task settings and measurements are included.
* Column definitions follow the [Harness Leaderboard scoring method](https://huggingface.co/spaces/harness-hub/harness-leaderboard/blob/b440a1d965b6a02f991521321de96a6c56d5c76d/hlb/scoring.py). The macro rate gives each file type equal weight, then each task equal weight. All 3 counts tasks that passed all three attempts, Any of 3 counts those with at least one success. The index is **70 × macro / best macro + 30 × cheapest cost per trial / own cost per trial**. An index of 100 means best on these two dimensions among the submitted candidates. It does not imply perfect task completion.
* See the [score report](report.json) for paired 95% bootstrap intervals over 2,000 resamples within each format. Two tasks per format give very coarse intervals. The accuracy differences versus the standard setup include zero. No general improvement or official rank can be inferred.

## Reproduce the table

The scorer needs only Python 3.11+. Run in this directory.

```sh
python document_score.py --manifest manifest.json --input trials.jsonl --weight 70
python -B -m unittest test_document_score.py
```

[Trial measurements](trials.jsonl) · [Per-file checks](rubrics.jsonl) · [Frozen grader checksums](SHA256SUMS) · [French checksums](SHA256SUMS.fr)

For a new comparison, freeze the task manifest first. Use one setup label bound to the same model, provider, effort, tools, task versions and limits. Each candidate must have three attempts per task. The scorer excludes incomplete panels, cancellations, infrastructure failures, missing or zero costs and single-candidate panels from the overall index. Use weights 0 to 100 in steps of 10. Run the offline regression catalog separately.
