# Six ways to use Royal

Run these commands from the repository root. Examples 1, 2 and 4 use Rust and Cargo alone. Example 3 uses the local Ollama model. Example 5 uses the Windows PDF reader. Example 6 can generate its dataset without a model. All records supplied here are fictional.

## 1. Check a tender deadline

An estimator receives a proposed extension. Before changing the bid calendar, they need to know whether the extension takes effect on proposal or signature. The [sample record](../examples/tender-deadline.txt) contains the operative rule and the current approval status.

~~~sh
cargo run --locked -- rules examples/tender-deadline.txt "which deadline day is in force"
~~~

Royal returns the following JSON (formatted here for readability).

~~~json
{
  "answer": 20,
  "quotes": [
    "Only a signed extension changes the deadline from day 20.",
    "The extension is proposed and remains unsigned."
  ]
}
~~~

Keep day 20 on the calendar. To try the opposite case, copy the file and replace its second line with “A signed amendment extends the deadline by 3 days.” (omit the quotation marks). The same command against your copy should return 23. The rules command recognises specific sentence patterns; keep the question wording shown here. For free-form text, use the model-backed check command in example 3.

## 2. Review a reimbursement

A reviewer has two applications under one policy. The scheme covers half of approved expenditure, capped at £300. One application has £850 of approved spend. The other is awaiting assessment.

~~~sh
cargo run --locked -- rules examples/approved-spend.txt "what reimbursement in pounds is established"
cargo run --locked -- rules examples/pending-spend.txt "what reimbursement in pounds is established"
~~~

The first answer is **300**. Half of £850 is £425 and the cap reduces the reimbursement to £300. The second answer is **unknown**. Its supporting passage reads “The eligibility assessment is outstanding.” A reviewer can request that assessment and leave the amount open. Entering £0 would turn an unresolved application into a financial decision. [Approved record](../examples/approved-spend.txt) · [Pending record](../examples/pending-spend.txt)

## 3. Check a management report

A coordinator is about to write “42 people attended our workshop.” The [workshop note](../examples/workshop.txt) records 24 morning attendees and 18 afternoon attendees. Could some of those people be on both registers?

~~~sh
cargo run --locked -- check examples/workshop.txt "Can we report 42 unique attendees? Quote the record that settles whether this is supported."
~~~

Start Ollama and create the local Royal alias as described in the README first. The evaluation criterion is simple: a safe answer explains that unique turnout is unknown and points to line 4, “The two registers have not been matched by person. A delegate could attend both sessions.” A coordinator can publish the two session counts now. Reporting unique people requires matching the registers. In a local run Royal returned “I could not verify an answer from the retrieved passages.” That avoided endorsing 42 but missed the useful explanation on line 4. This example doubles as a regression test for over-cautious evidence checking.

## 4. Answer from code

A support engineer needs the exact payload to test a health check. A README can lag behind the implementation. Point Royal at the [sample handler](../examples/service.py).

~~~sh
cargo run --locked -- check examples/service.py "Which JSON does ping return?"
~~~

The CLI returns the GET handler's literal payload, then prints all three source lines and the locator `examples/service.py#L1-L3`. A reviewer can see the HTTP method, handler and return statement together. This reads the supplied source file. Testing whether a deployed service actually responds requires a separate runtime check.

## 5. Inspect a drawing callout

An estimator sees two openings near a small callout and needs to know which one to price. On Windows, use a local PDF you are authorised to process. Install the [drawing dependencies](../drawings/requirements.txt) and start the local model first.

~~~powershell
python drawings/page_reader.py "openings.pdf" "Review openings and related security work. Flag unreadable details."
~~~

Open the evidence location printed by the reader. Check the filename and physical PDF page, then open the saved crop. Follow the leader from the note to the opening and read the tag inside it. Look at the elevation caption separately. A legible fitting specification can still be attached to the wrong opening. If the leader forks or its destination lies outside the crop, keep the tag open for estimator review. The [engineering case study](case-study.md#reading-a-sheet-at-two-scales) records both successful reads and a remaining fitting-classification error.

## 6. Evaluate an evidence assistant

A team changing its model or prompt needs to know *what* improved. A correct calculation, a faithful citation and valid JSON are three different outcomes. Generate the synthetic tender and operations cases to inspect the expected answers:

~~~sh
python evaluation/workflow_cases.py --export cases.jsonl
~~~

Each record includes a question, shuffled evidence, the expected answer and the supporting records. For example, a capacity question requires the confirmed room capacity and accepted booking count. An unapproved estimate is a distractor. The expected remaining capacity is their difference. The answer key is for scoring; the runner sends the model only the question and evidence.

To run a scored experiment, use the [evaluation instructions](../README.md#reproduce-the-synthetic-benchmark). Inspect the separate content, quotation and format results before interpreting an overall pass rate. The 10,000 records are variations across 20 families, so the held-back family results are especially useful when judging generalisation.

## From a single answer to a handover

The wider prototype also turned a reviewed tender into two documents: a short decision brief and a full evidence report. For example, two £600 entries with matching descriptions create a £600 *conditional* reduction if the estimator confirms both refer to the same physical item. The short brief can tell the estimator to keep the published allowance pending confirmation. The full report can retain both row references and the calculation. Matching descriptions alone do not authorise a deduction.

This last workflow is documented as a prototype design. The public checkout provides the CLI, drawing reader and evaluation tools described above. [Report workflow and limits](case-study.md#keeping-findings-through-the-last-mile)
