mod citations;
mod record_math;
use serde_json::{Value, json};
use std::{
    fs,
    io::Write,
    process::{Command, Stdio},
};
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn local_api(endpoint: &str, body: Value) -> Result<Value> {
    let mut child = Command::new(if cfg!(windows) { "curl.exe" } else { "curl" })
        .args([
            "-q",
            "--silent",
            "--show-error",
            "--fail",
            "--noproxy",
            "*",
            "--max-time",
            "300",
            "-H",
            "Content-Type: application/json",
            "--data-binary",
            "@-",
            &format!("http://127.0.0.1:11434/api/{endpoint}"),
        ])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    child
        .stdin
        .take()
        .ok_or("Missing stdin")?
        .write_all(body.to_string().as_bytes())?;
    let output = child.wait_with_output()?;
    if !output.status.success() {
        return Err("Local inference failed. Check Ollama and the royal model alias.".into());
    }
    Ok(serde_json::from_slice(&output.stdout)?)
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    match args.as_slice() {
        [cmd, q] if cmd == "ask" => {
            let result = local_api(
                "chat",
                json!({"model":"royal","stream":false,"messages":[{"role":"user","content":q}]}),
            )?;
            println!(
                "{}",
                result["message"]["content"]
                    .as_str()
                    .ok_or("Missing answer")?
            );
        }
        [cmd, file, q] if cmd == "check" => {
            let source = fs::read_to_string(file)?;
            let passage = citations::Passage {
                label: file.clone(),
                url: format!("{file}#L1-L{}", source.lines().count()),
                text: source,
            };
            let sources = [passage];
            let answer = match citations::direct_return(q, &sources)? {
                Some(answer) => answer,
                None => citations::checked(q, &sources)?,
            };
            println!("{answer}");
        }
        [cmd, file, q] if cmd == "rules" => println!(
            "{}",
            record_math::solve(&fs::read_to_string(file)?, q)
                .ok_or("Unsupported record pattern")?
        ),
        _ => return Err(
            "Usage: royal-ai ask QUESTION | check TEXT_FILE QUESTION | rules RECORD_FILE QUESTION"
                .into(),
        ),
    }
    Ok(())
}
