use super::GlossaryIndex;
use pyo3::{exceptions::PyValueError, prelude::*};

#[pyclass(name = "Index", frozen)]
struct Index(GlossaryIndex);

#[pymethods]
impl Index {
    #[new]
    fn new(terms: Vec<(String, Vec<String>)>) -> PyResult<Self> {
        GlossaryIndex::new(terms)
            .map(Self)
            .map_err(PyValueError::new_err)
    }
    fn search(&self, query: &str, limit: usize) -> Vec<(&str, &str)> {
        self.0
            .search(query, limit)
            .into_iter()
            .map(|h| (h.id.as_str(), h.matched.as_str()))
            .collect()
    }
    fn detect(&self, text: &str) -> Vec<(&str, &str)> {
        self.0
            .detect(text)
            .into_iter()
            .map(|h| (h.id.as_str(), h.matched.as_str()))
            .collect()
    }
}

#[pymodule]
fn glossary_search(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Index>()
}
