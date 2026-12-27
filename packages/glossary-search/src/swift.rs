use super::GlossaryIndex;
use std::collections::BTreeMap;
use std::ffi::{CStr, CString, c_char};
use std::ptr::null_mut;

#[unsafe(no_mangle)]
unsafe extern "C" fn glossary_index_new(terms: *const c_char) -> *mut GlossaryIndex {
    let json = unsafe { CStr::from_ptr(terms) }.to_bytes();
    let Ok(map) = serde_json::from_slice::<BTreeMap<String, Vec<String>>>(json) else {
        return null_mut();
    };
    match GlossaryIndex::new(map.into_iter().collect()) {
        Ok(index) => Box::into_raw(Box::new(index)),
        Err(_) => null_mut(),
    }
}

#[unsafe(no_mangle)]
unsafe extern "C" fn glossary_search(
    index: &GlossaryIndex,
    query: *const c_char,
    limit: usize,
) -> *mut c_char {
    let Ok(query) = unsafe { CStr::from_ptr(query) }.to_str() else {
        return null_mut();
    };
    let hits: Vec<_> = index
        .search(query, limit)
        .into_iter()
        .map(|hit| &hit.id)
        .collect();
    serde_json::to_string(&hits)
        .ok()
        .and_then(|json| CString::new(json).ok())
        .map_or(null_mut(), CString::into_raw)
}

#[unsafe(no_mangle)]
unsafe extern "C" fn glossary_index_free(index: *mut GlossaryIndex) {
    unsafe { drop(Box::from_raw(index)) }
}

#[unsafe(no_mangle)]
unsafe extern "C" fn glossary_results_free(results: *mut c_char) {
    unsafe { drop(CString::from_raw(results)) }
}
