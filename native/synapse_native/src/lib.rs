// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Author: Thế Vị (@TeeVee98) | MIT License

//! Optional Rust/PyO3 accelerator implementing byte-identical hot-path
//! equivalents for `tools/context/native_accel.py`.

use pyo3::exceptions::PyFileNotFoundError;
use pyo3::prelude::*;
use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{BufReader, Read};

#[derive(Copy, Clone, PartialEq, Eq)]
enum LexState {
    Normal,
    LineComment,
    BlockComment,
    DoubleQuote,
    SingleQuote,
    Backtick,
}

#[pyfunction]
fn strip_comments_and_strings_fast(source: &str, language: &str) -> String {
    let chars: Vec<char> = source.chars().collect();
    let n = chars.len();
    let mut out = String::with_capacity(source.len());
    let mut i = 0;
    let mut state = LexState::Normal;

    let is_c_like = matches!(language, "typescript" | "javascript" | "java" | "groovy");
    let is_hash_comment = matches!(language, "python" | "groovy");
    let supports_backtick = matches!(language, "typescript" | "javascript");

    while i < n {
        let c = chars[i];
        let nxt = if i + 1 < n { chars[i + 1] } else { '\0' };

        match state {
            LexState::Normal => {
                if is_c_like && c == '/' && nxt == '/' {
                    state = LexState::LineComment;
                    out.push_str("  ");
                    i += 2;
                } else if is_c_like && c == '/' && nxt == '*' {
                    state = LexState::BlockComment;
                    out.push_str("  ");
                    i += 2;
                } else if is_hash_comment && c == '#' {
                    state = LexState::LineComment;
                    out.push(' ');
                    i += 1;
                } else if c == '"' {
                    state = LexState::DoubleQuote;
                    out.push(' ');
                    i += 1;
                } else if c == '\'' {
                    state = LexState::SingleQuote;
                    out.push(' ');
                    i += 1;
                } else if supports_backtick && c == '`' {
                    state = LexState::Backtick;
                    out.push(' ');
                    i += 1;
                } else {
                    out.push(c);
                    i += 1;
                }
            }
            LexState::LineComment => {
                if c == '\n' {
                    state = LexState::Normal;
                    out.push('\n');
                } else {
                    out.push(' ');
                }
                i += 1;
            }
            LexState::BlockComment => {
                if c == '*' && nxt == '/' {
                    state = LexState::Normal;
                    out.push_str("  ");
                    i += 2;
                } else {
                    out.push(if c == '\n' { '\n' } else { ' ' });
                    i += 1;
                }
            }
            LexState::DoubleQuote | LexState::SingleQuote | LexState::Backtick => {
                let delim = match state {
                    LexState::DoubleQuote => '"',
                    LexState::SingleQuote => '\'',
                    LexState::Backtick => '`',
                    _ => unreachable!(),
                };
                if c == '\\' {
                    if i + 1 < n {
                        out.push(' ');
                        out.push(if nxt == '\n' { '\n' } else { ' ' });
                        i += 2;
                    } else {
                        out.push(' ');
                        i += 1;
                    }
                } else if c == delim {
                    state = LexState::Normal;
                    out.push(' ');
                    i += 1;
                } else {
                    out.push(if c == '\n' { '\n' } else { ' ' });
                    i += 1;
                }
            }
        }
    }

    out
}

#[pyfunction]
fn sha256_file_digest_fast(path: &str) -> PyResult<String> {
    let file = File::open(path).map_err(|_| PyFileNotFoundError::new_err(format!("File not found: {path}")))?;
    let mut reader = BufReader::new(file);
    let mut hasher = Sha256::new();
    let mut buf = [0u8; 65536];
    loop {
        let count = reader.read(&mut buf)?;
        if count == 0 {
            break;
        }
        hasher.update(&buf[..count]);
    }
    let digest = hasher.finalize();
    let mut hex = String::with_capacity(64);
    for byte in digest {
        hex.push_str(&format!("{byte:02x}"));
    }
    Ok(hex)
}

#[pymodule]
fn _synapse_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(strip_comments_and_strings_fast, m)?)?;
    m.add_function(wrap_pyfunction!(sha256_file_digest_fast, m)?)?;
    Ok(())
}
