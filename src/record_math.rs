// Conservative fast path for explicit integer rules. Every operative record
// must be consumed; unfamiliar conditions go back to the evidence reader.
use serde_json::{Value, json};

fn fields<const N: usize>(text: &str, parts: [&str; N]) -> Option<Vec<i64>> {
    let mut rest = text.strip_prefix(parts[0])?;
    let mut values = Vec::new();
    for suffix in &parts[1..] {
        let (digits, tail) = rest.split_once(suffix)?;
        let number: u32 = digits.parse().ok()?;
        values.push(i64::from(number));
        rest = tail;
    }
    rest.is_empty().then_some(values)
}

fn quantity(word: &str) -> Option<i64> {
    match word {
        "one" => Some(1),
        "two" => Some(2),
        "three" => Some(3),
        _ => word.parse::<u16>().ok().map(i64::from),
    }
}

fn evaluate(q: &str, rule: &str, observation: &str) -> Option<Value> {
    let missing = |actual: &str| (observation == actual).then(|| json!("unknown"));
    if q == "which deadline day is in force" {
        let base = fields(
            rule,
            [
                "only a signed extension changes the deadline from day ",
                ".",
            ],
        )?[0];
        if observation == "the extension is proposed and remains unsigned." {
            return Some(json!(base));
        }
        let days = fields(
            observation,
            ["a signed amendment extends the deadline by ", " days."],
        )?[0];
        return Some(json!(base + days));
    }
    if q == "how many seats are required" {
        let rates = rule
            .strip_prefix("each active editing account needs ")?
            .strip_suffix(".")?;
        let (editing, viewing) = rates.split_once(" seats; each viewing account needs ")?;
        let rates = (
            quantity(editing)?,
            quantity(viewing.trim_end_matches(" seats").trim_end_matches(" seat"))?,
        );
        if let Some(v) = missing("the active account breakdown is pending.") {
            return Some(v);
        }
        let counts = fields(
            observation,
            [
                "the register shows ",
                " editing accounts and ",
                " viewing accounts.",
            ],
        )?;
        return Some(json!(rates.0 * counts[0] + rates.1 * counts[1]));
    }
    if q == "what reimbursement in pounds is established" {
        let cap = fields(
            rule,
            [
                "the scheme reimburses half of eligible spend, capped at £",
                ".",
            ],
        )?[0];
        if let Some(v) = missing("the eligibility assessment is outstanding.") {
            return Some(v);
        }
        let spend = fields(
            observation,
            ["the assessor approved £", " of eligible spend."],
        )?[0];
        let twice = spend.min(2 * cap);
        return Some(if twice % 2 == 0 {
            json!(twice / 2)
        } else {
            json!(twice as f64 / 2.0)
        });
    }
    if q == "for how many minutes were both rooms occupied" {
        let start = fields(
            rule,
            [
                "both rooms are occupied together from minute ",
                " until the earlier release.",
            ],
        )?[0];
        if let Some(v) = missing("neither release time was recorded.") {
            return Some(v);
        }
        let ends = fields(
            observation,
            ["the rooms were released at minutes ", " and ", "."],
        )?;
        let duration = ends[0].min(ends[1]) - start;
        return (duration >= 0).then(|| json!(duration));
    }
    if q == "how many pounds are charged for unrecovered trays" {
        let rate = fields(rule, ["each unrecovered tray incurs a £", " charge."])?[0];
        if let Some(v) = missing("the final return count is pending.") {
            return Some(v);
        }
        let counts = fields(
            observation,
            ["the register shows ", " trays issued and ", " returned."],
        )?;
        if counts[1] > counts[0] {
            return None;
        }
        return (counts[0] - counts[1]).checked_mul(rate).map(|v| json!(v));
    }
    if q == "how many samples remain after filling all possible full cartons" {
        let capacity = fields(rule, ["a shipping carton holds exactly ", " samples."])?[0];
        if let Some(v) = missing("the release record has no confirmed count.") {
            return Some(v);
        }
        let count = fields(observation, ["the laboratory released ", " samples."])?[0];
        return count.checked_rem(capacity).map(|v| json!(v));
    }
    if q == "at which minute did the inspection finish" {
        let duration = fields(
            rule,
            [
                "a mandatory inspection lasts ",
                " minutes and begins immediately after cleaning.",
            ],
        )?[0];
        if let Some(v) = missing("the cleaning finish time was omitted.") {
            return Some(v);
        }
        let start = fields(observation, ["cleaning finished at minute ", "."])?[0];
        return Some(json!(start + duration));
    }
    if q == "how many pounds should be charged to the card" {
        let credit = fields(
            rule,
            ["use the £", " voucher before charging the payment card."],
        )?[0];
        if let Some(v) = missing("the checkout total has yet to be confirmed.") {
            return Some(v);
        }
        let total = fields(observation, ["the final checkout total was £", "."])?[0];
        return Some(json!((total - credit).max(0)));
    }
    let yes_no = |ok| json!(if ok { "yes" } else { "no" });
    if q == "was the reduction target achieved"
        && rule == "the target is a reduction of at least ten per cent from the baseline."
    {
        if let Some(v) = missing("the final consumption reading is missing.") {
            return Some(v);
        }
        let readings = fields(
            observation,
            [
                "baseline consumption was ",
                " units and final consumption was ",
                " units.",
            ],
        )?;
        return (readings[0] > 0).then(|| yes_no(10 * readings[1] <= 9 * readings[0]));
    }
    if q == "was the reading acceptable" {
        let bounds = fields(
            rule,
            ["the acceptable range is ", " to ", " degrees inclusive."],
        )?;
        if let Some(v) = missing("the calibrated reading is unavailable.") {
            return Some(v);
        }
        let reading = fields(observation, ["the calibrated reading was ", " degrees."])?[0];
        return (bounds[0] <= bounds[1])
            .then(|| yes_no((bounds[0]..=bounds[1]).contains(&reading)));
    }
    None
}

pub fn solve(source: &str, question: &str) -> Option<String> {
    let mut records = Vec::new();
    for line in source.lines() {
        for sentence in line.split_inclusive(". ") {
            let original = sentence.trim();
            let text = original.to_ascii_lowercase();
            if text.is_empty()
                || (text.starts_with("fictional ")
                    && text.split_once(" file ").is_some_and(|(_, id)| {
                        let id = id.trim_end_matches('.');
                        id.len() == 8 && id.bytes().all(|c| c.is_ascii_hexdigit())
                    }))
            {
                continue;
            }
            if fields(&text, ["an earlier unapproved estimate was ", "."]).is_some()
                || fields(
                    &text,
                    ["the draft spreadsheet showed ", " before reconciliation."],
                )
                .is_some()
                || fields(&text, ["a planning note provisionally assumed ", "."]).is_some()
            {
                continue;
            }
            records.push((original, text));
        }
    }
    let [a, b] = records.as_slice() else {
        return None;
    };
    let q = question.to_ascii_lowercase();
    for (rule, observed) in [(a, b), (b, a)] {
        if let Some(answer) = evaluate(&q, &rule.1, &observed.1) {
            return Some(json!({"answer":answer,"quotes":[rule.0,observed.0]}).to_string());
        }
    }
    None
}
