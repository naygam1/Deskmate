//! The desktop window, and what the PC and the phone work out alike.
mod calendar;
mod clock;
#[cfg(feature = "desktop")]
mod desktop;
mod design;
mod model;

use jni::objects::{JByteArray, JObject, JString};
use jni::sys::jbyteArray;
use jni::JNIEnv;
use serde_json::{json, Value};

fn dispatch(operation: &str, payload: &[u8]) -> Result<Value, String> {
    let data: Value = serde_json::from_slice(payload).map_err(|e| e.to_string())?;
    match operation {
        "design" => Ok(design::design(data["phone"] == true)),
        #[cfg(feature = "desktop")]
        "views" => Ok(desktop::views()),
        "tabs" => Ok(design::tabs(&data)),
        "window" => Ok(design::window(&data)),
        "greeting" => Ok(design::greeting(data["hour"].as_u64().unwrap_or_default())),
        "calendar" => calendar::calendar(data),
        "clock" => clock::clock(&data),
        "when" => clock::when(&data),
        "alarms" => clock::alarms(&data),
        "memories" => model::memories(&data),
        "reminders" => model::reminders(&data),
        "reconcile" => model::reconcile(&data),
        "stream" => model::stream(&data),
        _ => Err("Unknown operation.".to_owned()),
    }
}

// Never unwind across a platform boundary. JSON strings escape embedded NULs.
fn reply(operation: &str, payload: &[u8]) -> String {
    let result = std::panic::catch_unwind(|| dispatch(operation, payload));
    match result {
        Ok(Ok(data)) => data.to_string(),
        Ok(Err(error)) => json!({"nativeError": error}).to_string(),
        Err(_) => json!({"nativeError":"That data couldn't be displayed."}).to_string(),
    }
}

#[no_mangle]
pub extern "system" fn Java_deskmate_phone_Native_run(
    mut env: JNIEnv,
    _receiver: JObject,
    operation: JString,
    payload: JByteArray,
) -> jbyteArray {
    let result = (|| -> jni::errors::Result<_> {
        let name: String = env.get_string(&operation)?.into();
        let bytes = env.convert_byte_array(payload)?;
        let answer = reply(&name, &bytes);
        Ok(env.byte_array_from_slice(answer.as_bytes())?.into_raw())
    })();
    result.unwrap_or_else(|_| {
        if !env.exception_check().unwrap_or(true) {
            let _ = env.throw_new("java/lang/IllegalStateException", "Could not transfer the data.");
        }
        std::ptr::null_mut()
    })
}

#[cfg(feature = "desktop")]
mod desktop_api {
    use std::ffi::{c_char, CStr, CString};

    /// Both arguments must point to live, NUL-terminated strings for the call.
    #[no_mangle]
    pub unsafe extern "C" fn deskmate_model(operation: *const c_char, payload: *const c_char) -> *mut c_char {
        if operation.is_null() || payload.is_null() { return std::ptr::null_mut(); }
        let name = CStr::from_ptr(operation).to_str().unwrap_or_default();
        let result = super::reply(name, CStr::from_ptr(payload).to_bytes());
        CString::new(result).map(CString::into_raw).unwrap_or(std::ptr::null_mut())
    }

    /// Free exactly once, using the original pointer returned by deskmate_model.
    #[no_mangle]
    pub unsafe extern "C" fn deskmate_model_free(result: *mut c_char) {
        if !result.is_null() { drop(CString::from_raw(result)); }
    }
}
#[cfg(all(windows, feature = "desktop"))]
mod windows_host;
