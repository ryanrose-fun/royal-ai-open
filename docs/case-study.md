# Building Royal: from local chat to evidence a reviewer can inspect

## The design decision

I started with an 8B local assistant and moved to a quantised 14B reasoning model. More capacity helped me explore harder questions, but it did little for a problem like an invented delivery date. To calculate a late charge, the assistant first needs evidence of the agreed date, the actual date and the applicable rule. A supplier asserting a maximum charge supplies a claim worth investigating. Treating that claim as a signed agreement produces a precise but unsupported answer.

I moved work out of the model where I could specify a reliable operation. Rust handles explicit record rules and verifies source ranges. Python handles document rasterisation and synthetic evaluation. Ollama provides local inference for claims and images that require interpretation. The public CLI makes those responsibilities visible in a small executable.

## How a source becomes a citation

For a question about code, the reader first tries to recognise a narrow case: a matching named handler or a branch with an explicit return. It checks the method or condition before emitting the source lines. For general prose it asks the model to identify a claim and a passage range. Royal checks the source index and line boundaries, extracts the words from the supplied file, and asks whether the quoted passage supports the claim in context. It can reject an unsupported claim or correct a premise. A real quotation can still be irrelevant, and the semantic judge can still be wrong. The retained source location makes that judgement inspectable.

The included ping example shows why a narrowly scoped shortcut is useful. It produces an exact answer immediately for the matching handler. The Rust regression test changes the method and verifies that this shortcut declines. See [citation implementation](../src/citations.rs) and [record rules](../src/record_math.rs).

## Reading a sheet at two scales

A full-page preview often preserves the overall layout while losing a small opening reference. A close-up can make a tag readable while cutting off the leader that associates it with the note. The drawing reader uses low-resolution views to find candidates and renders overlapping detail and context crops to address both failure modes.

A synthetic regression sheet had an access hatch tagged R4. An early pass read the elevation and fitting and omitted R4. A separate two-opening sheet was more revealing: two visual readings agreed on a single tag even though the line forked. I added a pixel check for a horizontal stem splitting into diagonal arms and an explicit review flag. The final local reader run recovered R4 in 5.1 seconds, identified C6 on a separate courtyard sheet in 10.2 seconds, and flagged the forked leader in 7.5 seconds. These were individual reader timings on development hardware; sheets with other leader styles, mirrors, clutter or clipped callouts can behave differently. The fresh sheet also exposed a separate error: a scope note was repeated as a fitting description. Correct tag identification alone did not make the whole output correct. [Drawing reader](../drawings/page_reader.py)

## What the benchmark got wrong

I generated evidence tasks with governing records, distractors, missing inputs and exact source strings. In one run, 3,519 development responses received zero strict passes. Inspection showed that the model sometimes supplied the right value and evidence under keys of its own choosing. For instance, a combined count of 436 was supported by two records containing 428 and 8. A downstream consumer expecting the agreed field names could not reliably consume the result.

I stopped the run and preserved its responses. A separate diagnostic found the expected answer in 2,937 responses and the correct citation set in 2,039 under the diagnostic matching rules. These counts are independent. They are neither a combined accuracy score nor held-out results.

I then constrained generation with an object schema requiring an answer and an array of exact quotes. Six fresh local development questions all met the format; three passed both content checks. The remaining answers accepted a provisional purchase order, missed an explicit zero separate allowance and missed a quantity-times-rate calculation. This changed the next engineering question from “why is everything failing?” to three specific evidence and arithmetic defects. No held-back question was consumed in that check. [Generator, schema and grader](../evaluation/workflow_cases.py)

## Keeping findings through the last mile

In the wider local prototype, a short decision brief and a longer evidence report initially allowed different details to survive summarisation. I moved commercial findings into a shared representation before rendering either document. The short brief could then carry a conditional cost warning while the full report preserved the two source rows and the arithmetic. An included price and an unresolved quantity overlap could coexist without creating an unnecessary request for a new price. Replaying a saved evidence packet yielded byte-identical report pairs. This established repeatability for that packet; the more meaningful deployment metric would be how much correction an estimator needs on a fresh enquiry.

I also separated job intake from model availability. A local synthetic test submitted a tender while the worker was disabled, restarted intake, generated both reports and denied another client's key access. That experiment established local persistence and report ownership. It did not establish the availability, residency or recovery properties of a hosted production service.

## What I would measure next

I would freeze the prompt and grader, run unseen families, and publish answer accuracy, citation accuracy and format compliance by family. For drawings I would score tag, location, fitting and appropriate abstention separately. For a full review I would measure elapsed time to an accepted report and the number of material corrections it took to get there. Those tests connect an engineering change to the work a reviewer actually has to do.

[Try six practical workflows with sample records and commands.](use-cases.md)
