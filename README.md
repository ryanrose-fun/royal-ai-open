# Royal AI

Royal is a local evidence assistant built around a Rust command-line application, Ollama and a 14B Ministral model. Give it a text file and a question and it can return a claim, its source passage and a line reference. A separate Windows drawing reader looks for callouts in scanned sheets and retains image crops for inspection.

I built Royal to investigate a practical question: when someone asks an AI to review a pack of evidence, how can the reviewer tell which parts of the answer they can act on? The most informative results came from examining wrong answers, including a test that initially scored every response as a failure. [Read the engineering case study](docs/case-study.md).

## Try it in a minute

Install a current stable Rust toolchain with Cargo. The supplied example uses a deterministic code path and runs without a GPU or model download.

~~~sh
cargo test --locked
cargo run --locked -- check examples/service.py "Which JSON does ping return?"
~~~

The command prints the handler, its literal return value and the locator `examples/service.py#L1-L3`. Change the question to ask about a different HTTP method and the deterministic reader declines the match. The general evidence checker then requires a running model.

## Use the local model

Install Ollama and curl, start Ollama on its default loopback address, then run these commands from this repository. The first command downloads weights and defines the local model alias.

~~~sh
ollama create royal -f Modelfile
cargo run --locked -- ask "Explain the difference between an estimate and an approved allowance."
cargo run --locked -- check examples/service.py "What does the ping endpoint return?"
~~~

The alias is called `royal`. Use a separate Ollama installation if you already maintain an alias with that name. Optional citation tracing writes source text and questions to the directory specified by `ROYAL_TRACE_DIR`. Choose a private local folder if you enable it.

## Read a drawing

On Windows with Python 3, PowerShell and Windows OCR available, install the drawing dependencies and run the reader with a local PDF. Start Ollama with the Royal model for visual readings.

~~~powershell
python -m pip install -r drawings/requirements.txt
python drawings/page_reader.py "drawing.pdf" "Review openings and related security work. Flag unreadable details."
~~~

The reader prints a path to local evidence notes, coverage and any saved detail crops. Set `ROYAL_PAGE_OUTPUT` to control their location. Check a leader and its destination in the crop before using a tag for pricing.

## Reproduce the synthetic benchmark

~~~sh
python evaluation/workflow_cases.py --export cases.jsonl
python evaluation/workflow_cases.py
~~~

Export runs without inference. It generates 10,000 labelled synthetic records with expected answers. The second command runs the benchmark against local Ollama, saves progress under `royal-results/` and resumes there on restart. For a fresh experiment use a fresh working directory and invoke the script by absolute path. The full run can take hours. These are twenty parametrised workflow families. Eight thousand development questions precede two thousand questions from four separate families held back from lesson selection. The runner scores answer, exact citations and format separately. Its feedback updates the prompt for subsequent questions. Model weights remain those supplied by the model publisher.

## Release scope and licence

This public edition contains the evidence CLI, drawing reader and synthetic evaluation harness. The case study also describes report generation and queued intake from the wider prototype. Those services are outside this release. The CLI runs locally; deploying an endpoint in a particular jurisdiction requires separate infrastructure and verification.

Royal application source is released under the [MIT licence](LICENSE). Ollama downloads model weights separately under the publisher's terms. [Ministral model card](https://huggingface.co/mistralai/Ministral-3-14B-Reasoning-2512-GGUF)
