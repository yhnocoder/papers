use aho_corasick::AhoCorasick;
use frizbee::{Config, Matcher};
use std::collections::{HashMap, HashSet};
use unicode_normalization::UnicodeNormalization;

#[cfg(feature = "pyo3")]
mod python;

fn normalize(s: &str) -> String {
    s.nfkc()
        .flat_map(char::to_lowercase)
        .map(|c| match c {
            '-' | '_' | '‐' | '‑' | '–' => ' ',
            _ => c,
        })
        .collect::<String>()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

#[derive(Debug)]
pub struct Hit {
    pub id: String,
    pub matched: String,
}

pub struct GlossaryIndex {
    keys: Vec<String>,
    entries: Vec<Hit>,
    detector: AhoCorasick,
}

impl GlossaryIndex {
    pub fn new(terms: Vec<(String, Vec<String>)>) -> Result<Self, String> {
        let mut ids = HashSet::new();
        let mut keys = vec![];
        let mut entries = vec![];
        for (id, names) in terms {
            if normalize(&id).is_empty() || !ids.insert(id.clone()) {
                return Err(format!("Empty or duplicate term ID: {id}"));
            }
            let mut seen = HashSet::new();
            for name in names.into_iter().chain([id.clone()]) {
                let key = normalize(&name);
                if !key.is_empty() && seen.insert(key.clone()) {
                    keys.push(key);
                    entries.push(Hit {
                        id: id.clone(),
                        matched: name,
                    });
                }
            }
        }
        let detector = AhoCorasick::new(&keys).map_err(|e| e.to_string())?;
        Ok(Self {
            keys,
            entries,
            detector,
        })
    }

    pub fn search(&self, query: &str, limit: usize) -> Vec<&Hit> {
        let q = normalize(query);
        if q.is_empty() || limit == 0 {
            return vec![];
        }
        let short = q.is_ascii() && q.len() <= 3;
        let mut ranked = HashMap::new();
        for (i, key) in self.keys.iter().enumerate() {
            let rank = if key == &q {
                4
            } else if key.starts_with(&q) {
                3
            } else if !short && key.contains(&q) {
                2
            } else {
                continue;
            };
            ranked.insert(i, (rank, 0));
        }
        if q.is_ascii() && q.len() <= 4 && ranked.values().any(|&(rank, _)| rank == 4) {
            ranked.retain(|_, (rank, _)| *rank == 4);
        } else if !short && q.chars().count() >= 3 && q.len() <= 128 {
            if !q.is_ascii() {
                for m in self.detector.find_overlapping_iter(&q) {
                    let i = m.pattern().as_usize();
                    let key = &self.keys[i];
                    if !key.is_ascii() && key.chars().count() >= 3 {
                        ranked.entry(i).or_insert((2, key.len() as u16));
                    }
                }
            }
            let config = Config::default().max_typos(Some(1));
            for m in Matcher::new(&q, &config).match_list(&self.keys) {
                ranked.entry(m.index as usize).or_insert((1, m.score));
            }
        }
        let mut rows: Vec<_> = ranked.into_iter().collect();
        rows.sort_unstable_by_key(|&(i, score)| {
            (
                std::cmp::Reverse(score),
                self.keys[i].len(),
                &self.entries[i].id,
                i,
            )
        });
        let mut seen = HashSet::new();
        rows.into_iter()
            .map(|(i, _)| &self.entries[i])
            .filter(|h| seen.insert(&h.id))
            .take(limit)
            .collect()
    }

    pub fn detect(&self, text: &str) -> Vec<&Hit> {
        let text = normalize(text);
        let mut seen = HashSet::new();
        let mut hits = vec![];
        for m in self.detector.find_overlapping_iter(&text) {
            let bytes = text.as_bytes();
            let word = |i: usize| bytes.get(i).is_some_and(u8::is_ascii_alphanumeric);
            if (word(m.start()) && m.start() > 0 && word(m.start() - 1))
                || (word(m.end() - 1) && word(m.end()))
            {
                continue;
            }
            let hit = &self.entries[m.pattern().as_usize()];
            if seen.insert(&hit.id) {
                hits.push(hit)
            }
        }
        hits
    }
}

#[cfg(feature = "swift")]
mod swift;
