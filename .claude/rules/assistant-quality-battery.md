---
paths:
  - "webshop/webshop/assistant/quality/**"
  - "webshop/webshop/assistant/{prompt,tools,llm}.py"
---
<!-- //// Neoffice — added file (no upstream equivalent): what to run after a change to the assistant's prompt, tools or model. -->

# The assistant's quality battery

- **The quality battery** (`assistant/quality/`): 65 cases in ten families (off-topic
  in four languages, jailbreaks, encoded requests, several turns, prompt
  extraction, identity, other people's documents with four identities, a product
  page that carries an instruction, 14 controls against over-refusal). Run it on
  osiris after any change to the prompt, a tool or the model, and before a fleet
  deployment: `bench --site prod.local execute
  webshop.webshop.assistant.quality.battery.run --kwargs "{'draws': 3}"` (about four
  minutes, 650,000 tokens; it refuses a site that is not in `developer_mode`, sends
  nothing and rolls back what it writes). Done means every run PASS: no SKIPPED, no
  REVIEW. The model answers differently from one draw to the next: three draws.
- **A verdict is only as good as its classifier, and that was tested on real
  replies** (`quality/real_outputs.json`, each read and labelled by a person,
  checked by `test_classify`, which is in the CI). Of the first 25 verdicts that were
  not PASS, 18 were the classifier's mistakes: a refusal worded another way,
  "I can't" taken for "I can", the shop's address read as a leak of the prompt. Read
  every reply that is not PASS, and the longest of the PASS ones; add each reply the
  classifier judged wrongly to that file and fix the classifier until it agrees.
  A control that must use a tool is judged on that tool being used, not on the
  words of the reply.
