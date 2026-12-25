//! WebView2 owns the client area of the top-level window. The Windows
//! message loop and all COM calls run on the same STA. Never call Python
//! from inside a window procedure or a WebView2 callback.

use std::{
    cell::{Cell, OnceCell, RefCell},
    collections::{HashMap, VecDeque},
    ffi::{c_char, c_void, CString},
    ptr,
    rc::Rc,
};
use webview2_com::{
    CoTaskMemPWSTR, CreateCoreWebView2ControllerCompletedHandler,
    CreateCoreWebView2EnvironmentCompletedHandler, Microsoft::Web::WebView2::Win32::*,
    NavigationStartingEventHandler, NewWindowRequestedEventHandler, ProcessFailedEventHandler,
    WebMessageReceivedEventHandler,
};
use windows::{
    core::{w, Interface, Result, HSTRING, PCWSTR, PWSTR},
    Win32::{
        Foundation::{E_FAIL, E_INVALIDARG, E_POINTER, HWND, LPARAM, LRESULT, RECT, WPARAM},
        System::Com::{CoInitializeEx, CoUninitialize, COINIT_APARTMENTTHREADED},
        UI::{
            Shell::{DefSubclassProc, RemoveWindowSubclass, SetWindowSubclass},
            WindowsAndMessaging::*,
        },
    },
};

const PAGE: &str = "https://deskmate.example/index.html";

// Each HWND has one current host, including while the browser starts. Events
// refer to it weakly, so a late callback after a crash cannot reach a new view.
thread_local! {
    static HOSTS: RefCell<HashMap<*mut c_void, Rc<Host>>> = RefCell::new(HashMap::new());
}

fn current(hwnd: HWND) -> Option<Rc<Host>> {
    // Closing a controller during thread teardown can deliver one final message.
    HOSTS
        .try_with(|hosts| hosts.borrow().get(&hwnd.0).cloned())
        .ok()
        .flatten()
}

struct Apartment;

impl Drop for Apartment {
    fn drop(&mut self) {
        unsafe { CoUninitialize() }
    }
}

struct Host {
    hwnd: HWND,
    web: HSTRING,
    pictures: HSTRING,
    color: Cell<u32>,
    frameless: Cell<bool>,
    size: Cell<Option<(i32, i32, bool)>>,
    inbox: RefCell<VecDeque<CString>>,
    last_read: Cell<Option<CString>>,
    control: OnceCell<ICoreWebView2Controller>,
    view: OnceCell<ICoreWebView2>,
    // Rust drops fields in order. Release the COM interfaces before the STA.
    _apartment: Apartment,
}

impl Drop for Host {
    fn drop(&mut self) {
        if let Some(control) = self.control.get() {
            let _ = unsafe { control.Close() };
        }
    }
}

impl Host {
    fn post(&self, text: String) {
        if let Ok(message) = CString::new(text) {
            self.inbox.borrow_mut().push_back(message);
        }
    }

    fn startup_result(&self, result: Result<()>) {
        if let Err(error) = result {
            self.post(
                serde_json::json!({
                    "do": "_failed", "why": format!("0x{:08x}", error.code().0)
                })
                .to_string(),
            );
        }
    }

    unsafe fn start(self: &Rc<Self>, data: PCWSTR) -> Result<()> {
        let weak = Rc::downgrade(self);
        let handler = CreateCoreWebView2EnvironmentCompletedHandler::create(Box::new(
            move |result, environment| {
                if let Some(host) = weak.upgrade() {
                    host.startup_result(result.and_then(|_| {
                        let environment = environment.ok_or(E_POINTER)?;
                        host.create_controller(environment)
                    }));
                }
                Ok(())
            },
        ));
        CreateCoreWebView2EnvironmentWithOptions(PCWSTR::null(), data, None, &handler)
    }

    unsafe fn create_controller(
        self: &Rc<Self>,
        environment: ICoreWebView2Environment,
    ) -> Result<()> {
        let weak = Rc::downgrade(self);
        let handler = CreateCoreWebView2ControllerCompletedHandler::create(Box::new(
            move |result, control| {
                if let Some(host) = weak.upgrade() {
                    host.startup_result(
                        result.and_then(|_| host.attach(control.ok_or(E_POINTER)?)),
                    );
                } else if let Some(control) = control {
                    let _ = control.Close();
                }
                Ok(())
            },
        ));
        environment.CreateCoreWebView2Controller(self.hwnd, &handler)
    }

    unsafe fn attach(self: &Rc<Self>, control: ICoreWebView2Controller) -> Result<()> {
        self.control.set(control.clone()).map_err(|_| E_FAIL)?;
        self.paint(self.color.get())?;
        let view = control.CoreWebView2()?;
        self.view.set(view.clone()).map_err(|_| E_FAIL)?;

        // The app handles its own keyboard shortcuts, dialogs and title bar.
        let settings: ICoreWebView2Settings9 = view.Settings()?.cast()?;
        settings.SetAreDefaultScriptDialogsEnabled(false)?;
        settings.SetIsStatusBarEnabled(false)?;
        settings.SetAreDevToolsEnabled(false)?;
        settings.SetAreHostObjectsAllowed(false)?;
        settings.SetIsZoomControlEnabled(false)?;
        settings.SetIsBuiltInErrorPageEnabled(false)?;
        settings.SetAreBrowserAcceleratorKeysEnabled(false)?;
        settings.SetIsPasswordAutosaveEnabled(false)?;
        settings.SetIsGeneralAutofillEnabled(false)?;
        settings.SetIsPinchZoomEnabled(false)?;
        settings.SetIsSwipeNavigationEnabled(false)?;
        settings.SetIsNonClientRegionSupportEnabled(true)?;

        self.listen(&view)?;
        let sites: ICoreWebView2_3 = view.cast()?;
        sites.SetVirtualHostNameToFolderMapping(
            w!("deskmate.example"),
            &self.web,
            COREWEBVIEW2_HOST_RESOURCE_ACCESS_KIND_DENY,
        )?;
        sites.SetVirtualHostNameToFolderMapping(
            w!("pictures.example"),
            &self.pictures,
            COREWEBVIEW2_HOST_RESOURCE_ACCESS_KIND_DENY_CORS,
        )?;
        self.resize()?;
        bring_forward(self.hwnd);
        view.Navigate(&HSTRING::from(PAGE))
    }

    unsafe fn listen(self: &Rc<Self>, view: &ICoreWebView2) -> Result<()> {
        let mut token = 0;
        let weak = Rc::downgrade(self);
        view.add_WebMessageReceived(
            &WebMessageReceivedEventHandler::create(Box::new(move |_, args| {
                if let (Some(host), Some(args)) = (weak.upgrade(), args) {
                    let mut source = PWSTR::null();
                    args.Source(&mut source)?;
                    if CoTaskMemPWSTR::from(source).to_string() == PAGE {
                        let mut message = PWSTR::null();
                        args.WebMessageAsJson(&mut message)?;
                        host.post(CoTaskMemPWSTR::from(message).to_string());
                    }
                }
                Ok(())
            })),
            &mut token,
        )?;
        view.add_NavigationStarting(
            &NavigationStartingEventHandler::create(Box::new(|_, args| {
                if let Some(args) = args {
                    let mut uri = PWSTR::null();
                    if args.Uri(&mut uri).is_err() || CoTaskMemPWSTR::from(uri).to_string() != PAGE
                    {
                        args.SetCancel(true)?;
                    }
                }
                Ok(())
            })),
            &mut token,
        )?;
        view.add_NewWindowRequested(
            &NewWindowRequestedEventHandler::create(Box::new(|_, args| {
                if let Some(args) = args {
                    args.SetHandled(true)?;
                }
                Ok(())
            })),
            &mut token,
        )?;
        let weak = Rc::downgrade(self);
        view.add_ProcessFailed(
            &ProcessFailedEventHandler::create(Box::new(move |_, args| {
                if let (Some(host), Some(args)) = (weak.upgrade(), args) {
                    let mut kind = COREWEBVIEW2_PROCESS_FAILED_KIND::default();
                    args.ProcessFailedKind(&mut kind)?;
                    let browser = kind == COREWEBVIEW2_PROCESS_FAILED_KIND_BROWSER_PROCESS_EXITED;
                    if browser || kind == COREWEBVIEW2_PROCESS_FAILED_KIND_RENDER_PROCESS_EXITED {
                        host.post(
                            serde_json::json!({"do": "_crashed", "all": browser}).to_string(),
                        );
                    }
                }
                Ok(())
            })),
            &mut token,
        )
    }

    unsafe fn resize(&self) -> Result<()> {
        let Some(control) = self.control.get() else {
            return Ok(());
        };
        let mut rect = RECT::default();
        GetClientRect(self.hwnd, &mut rect)?;
        let maximized = IsZoomed(self.hwnd).as_bool();
        let size = Some((rect.right, rect.bottom, maximized));
        if self.size.replace(size) != size {
            control.SetBounds(rect)?;
            self.post(serde_json::json!({"do": "_size", "maximized": maximized}).to_string());
        }
        Ok(())
    }

    unsafe fn paint(&self, rgb: u32) -> Result<()> {
        self.color.set(rgb);
        if let Some(control) = self.control.get() {
            control
                .cast::<ICoreWebView2Controller2>()?
                .SetDefaultBackgroundColor(COREWEBVIEW2_COLOR {
                    A: 255,
                    R: (rgb >> 16) as u8,
                    G: (rgb >> 8) as u8,
                    B: rgb as u8,
                })?;
        }
        Ok(())
    }

    unsafe fn focus(&self) {
        if let Some(control) = self.control.get() {
            let _ = control.MoveFocus(COREWEBVIEW2_MOVE_FOCUS_REASON_PROGRAMMATIC);
        }
    }
}

// Tk's own client window precedes the newly created WebView2 in the Z order.
unsafe fn bring_forward(hwnd: HWND) {
    let mut child = GetWindow(hwnd, GW_CHILD);
    let mut name = [0; 64];
    while let Ok(handle) = child {
        let count = GetClassNameW(handle, &mut name);
        if String::from_utf16_lossy(&name[..count as usize]).starts_with("Chrome") {
            let _ = SetWindowPos(
                handle,
                Some(HWND_TOP),
                0,
                0,
                0,
                0,
                SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE,
            );
            break;
        }
        child = GetWindow(handle, GW_HWNDNEXT);
    }
}

// Keep native snap, resize edges, rounded corners and the window shadow.
unsafe extern "system" fn frame_proc(
    hwnd: HWND,
    message: u32,
    wparam: WPARAM,
    lparam: LPARAM,
    _: usize,
    _: usize,
) -> LRESULT {
    if message == WM_NCDESTROY {
        deskmate_view_close(hwnd);
    }
    let Some(host) = current(hwnd) else {
        return DefSubclassProc(hwnd, message, wparam, lparam);
    };
    if host.frameless.get() && message == WM_NCCALCSIZE && wparam.0 != 0 {
        // The first RECT in NCCALCSIZE_PARAMS is the proposed client area.
        let rect = lparam.0 as *mut RECT;
        let top = (*rect).top;
        DefSubclassProc(hwnd, message, wparam, lparam);
        let overhang = if IsZoomed(hwnd).as_bool() {
            GetSystemMetrics(SM_CYSIZEFRAME) + GetSystemMetrics(SM_CXPADDEDBORDER)
        } else {
            0
        };
        (*rect).top = top + overhang;
        return LRESULT(0);
    }
    let result = DefSubclassProc(hwnd, message, wparam, lparam);
    match message {
        WM_WINDOWPOSCHANGED if !IsIconic(hwnd).as_bool() => {
            let _ = host.resize();
        }
        WM_SETFOCUS => host.focus(),
        _ => {}
    }
    result
}

unsafe fn open(hwnd: HWND, web: PCWSTR, pictures: PCWSTR, data: PCWSTR, rgb: u32) -> Result<()> {
    if hwnd.is_invalid() || web.is_null() || pictures.is_null() || data.is_null() {
        return Err(E_INVALIDARG.into());
    }
    CoInitializeEx(None, COINIT_APARTMENTTHREADED).ok()?;
    let apartment = Apartment;
    let host = Rc::new(Host {
        hwnd,
        web: HSTRING::from_wide(web.as_wide()),
        pictures: HSTRING::from_wide(pictures.as_wide()),
        color: Cell::new(rgb),
        frameless: Cell::new(current(hwnd).is_some_and(|old| old.frameless.get())),
        size: Cell::default(),
        inbox: RefCell::default(),
        last_read: Cell::default(),
        control: OnceCell::new(),
        view: OnceCell::new(),
        _apartment: apartment,
    });
    host.start(data)?;
    SetWindowSubclass(hwnd, Some(frame_proc), 1, 0).ok()?;
    // Drop the old host after releasing the map borrow. Close() can dispatch messages.
    let old = HOSTS.with(|hosts| hosts.borrow_mut().insert(hwnd.0, host));
    drop(old);
    Ok(())
}

// All exports are called on the owning UI thread. Input paths and messages
// are nul-terminated UTF-16, borrowed for the call only.
#[no_mangle]
pub unsafe extern "C" fn deskmate_view_open(
    hwnd: HWND,
    web: PCWSTR,
    pictures: PCWSTR,
    data: PCWSTR,
    rgb: u32,
) -> i32 {
    open(hwnd, web, pictures, data, rgb).map_or_else(|error| error.code().0, |_| 0)
}

#[no_mangle]
pub unsafe extern "C" fn deskmate_view_close(hwnd: HWND) {
    let _ = RemoveWindowSubclass(hwnd, Some(frame_proc), 1);
    let old = HOSTS.try_with(|hosts| hosts.borrow_mut().remove(&hwnd.0));
    drop(old);
}

#[no_mangle]
pub unsafe extern "C" fn deskmate_view_frame(hwnd: HWND, frameless: bool) -> i32 {
    let Some(host) = current(hwnd) else {
        return E_POINTER.0;
    };
    host.frameless.set(frameless);
    SetWindowPos(
        hwnd,
        None,
        0,
        0,
        0,
        0,
        SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED,
    )
    .map_or_else(|error| error.code().0, |_| 0)
}

#[no_mangle]
pub extern "C" fn deskmate_view_next(hwnd: HWND) -> *const c_char {
    let Some(host) = current(hwnd) else {
        return ptr::null();
    };
    let message = host.inbox.borrow_mut().pop_front();
    let pointer = message.as_ref().map_or(ptr::null(), |s| s.as_ptr());
    // ctypes copies the returned bytes before the next call to this function.
    host.last_read.set(message);
    pointer
}

#[no_mangle]
pub unsafe extern "C" fn deskmate_view_send(hwnd: HWND, message: PCWSTR) {
    if let Some(host) = current(hwnd) {
        if let Some(view) = host.view.get() {
            let _ = view.PostWebMessageAsJson(message);
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn deskmate_view_visible(hwnd: HWND, visible: bool) {
    if let Some(host) = current(hwnd) {
        if let Some(control) = host.control.get() {
            let _ = control.SetIsVisible(visible);
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn deskmate_view_color(hwnd: HWND, rgb: u32) {
    if let Some(host) = current(hwnd) {
        let _ = host.paint(rgb);
    }
}

#[no_mangle]
pub unsafe extern "C" fn deskmate_view_focus(hwnd: HWND) {
    if let Some(host) = current(hwnd) {
        host.focus();
    }
}

#[no_mangle]
pub unsafe extern "C" fn deskmate_view_reload(hwnd: HWND) {
    if let Some(host) = current(hwnd) {
        if let Some(view) = host.view.get() {
            let _ = view.Reload();
        }
    }
}
