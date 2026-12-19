# OfficeRL native editing development slice

Four small synthetic English editing tasks from [OfficeRL-500, Baidu Frontier Research](https://huggingface.co/datasets/baidu-frontier-research/OfficeRL-500/blob/f6af880165628ee53ff3423dd45af20b043c3e23/README.md), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The importer selects rows and separates inputs from scoring metadata. Instructions and file bytes are unmodified. Keep this attribution if redistributing the inputs. No dataset files are bundled.

| Zero-based train row | Native format | Seed bytes |
|---|---|---:|
| 3 | DOCX | 48,459 |
| 4 | PPTX | 52,111 |
| 5 | PPTX | 46,796 |
| 12 | DOCX | 48,217 |

This is a convenience sample selected for native format and small file size. Use it for development only. It cannot establish generalization, creation quality from a blank page, visual quality or a leaderboard rank.

## Reproduce

Run from this directory with Python 3.10+ and its standard library.

```sh
python -B officerl_test.py
python -B officerl.py
python -B officerl.py --output /tmp/office-dev
```

The first command runs offline. The other commands use four public Dataset Viewer row requests, with no account or model. They never fetch a full split. The viewer serves a moving revision, so the importer requires the pinned X-Revision, SHA-256 of each canonical row and SHA-256 of the native file. It stops on drift, missing revision or truncation. Preserve the verified inputs for repeat runs. The output path must be new.

For each case, **copy only** its workspace contents into a fresh isolated agent sandbox at `/workspace`, and send its `instruction.txt` as the user message. Keep the pristine original outside. Disable network access and provide no importer, task metadata, scoring reports or other cases to the solver. Save the final native document under the requested name.

## Scoring a returned file

The official [OfficeRL code](https://github.com/baidu-frontier-research/OfficeRL/tree/45c6a0329c968ccd27c8b2516b4795317241a410) is Apache-2.0. Use a separate trusted checkout at that commit, with its documented dependencies. The [upstream reward wrapper](https://github.com/baidu-frontier-research/OfficeRL/blob/45c6a0329c968ccd27c8b2516b4795317241a410/uni_agent/tasks/office_rl/reward.py) supplies the pristine seed and private checks. On the host, retain the first two outputs from `officerl.fetch(index)` privately when preparing a run. In an isolated offline evaluation process, call the [upstream metric](https://github.com/baidu-frontier-research/OfficeRL/blob/45c6a0329c968ccd27c8b2516b4795317241a410/officerl_rules/osworld_metric.py) as follows with those values and a clean directory containing only the copied candidate file.

```python
import json
from officerl_rules.osworld_metric import score_office_rules

score = score_office_rules(
    bundle / meta["target_name"], app=meta["app"], bundle_root=bundle,
    officerl_rules_task=json.loads(meta["officerl_rules_task_json"]),
    seed=seed, report_dir=private_report_dir, instance_id=meta["instance_id"],
)
```

Require regular files, bound evaluator time and memory, and inspect private reports for evaluator faults. Report missing deliverables separately and count them as zero. Formula recalculation only applies to spreadsheets. Import checks do not run the scorer and award no credit.
