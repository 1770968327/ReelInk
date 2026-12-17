//! Headless test harness. It uses the same Rust core as the desktop command.
use serde_json::{json, Value};
use std::{
    io::{self, BufRead},
    thread,
};
fn main() {
    let args: Vec<_> = std::env::args_os()
        .skip(1)
        .map(std::path::PathBuf::from)
        .collect();
    let core = reelink::Core::new(args[0].clone(), args[1].clone(), args[2].clone()).unwrap();
    thread::scope(|scope| {
        for line in io::stdin().lock().lines().map_while(Result::ok) {
            let request: Value = serde_json::from_str(&line).unwrap();
            let host = core.clone();
            scope.spawn(move || {
                let a = request["action"].as_str().unwrap();
                let result = if a == "_bench" {
                    host.benchmark_client()
                } else {
                    host.call(a, request["payload"].clone())
                };
                let id = &request["id"];
                let mut reply = json!({"id":id});
                match result {
                    Ok(value) => reply["result"] = value,
                    Err(e) => reply["error"] = json!(e),
                };
                println!("{reply}");
            });
        }
    });
    core.shutdown();
}
