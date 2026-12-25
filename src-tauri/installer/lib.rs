//! A presentation-only, x86 Unicode NSIS plug-in. No message loop of its own,
//! registry access, file operations, application logic or external runtime.
#![no_std]
#![cfg(target_arch = "x86")]
use core::{
    mem::zeroed,
    ptr::{null, null_mut},
};
use windows_sys::{
    core::{w, PCWSTR},
    Win32::{
        Foundation::*,
        Graphics::Gdi::*,
        UI::{
            Accessibility::HIGHCONTRASTW,
            Controls::{BST_HOT, WM_MOUSELEAVE},
            HiDpi::GetDpiForWindow,
            Input::KeyboardAndMouse::*,
            Shell::*,
            WindowsAndMessaging::*,
        },
    },
};
mod paint;

const PANEL: i32 = 248;
const WIDTH: i32 = 680;
const HEIGHT: i32 = 424;
const X: i32 = PANEL + 36;
const COL: i32 = WIDTH - X - 36;
const ART: i32 = 3701;
const SEPARATOR: i32 = 3702;
const HINT: i32 = 3703;
const FRAME: i32 = 3704;
const FIRST_FEATURE: i32 = 3710;
const LAYOUT: u32 = WM_APP + 0x528;
const WAIT_FOR_PAGE: usize = 0x653;
const STYLE_ID: usize = 0x6354;
const WHITE: u32 = 0xffffff;
const INK: u32 = 0x3f2313; // COLORREF in BGR order
const MUTED: u32 = 0x816653;
const BLUE: u32 = 0xe95d28;

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    // This no_std DLL has no unwinding across a Win32 callback boundary.
    unsafe { core::arch::asm!("ud2", options(noreturn)) }
}

#[derive(Clone, Copy)]
struct Fonts {
    title: HFONT,
    strong: HFONT,
    body: HFONT,
    small: HFONT,
}

impl Fonts {
    unsafe fn create(zh: bool) -> Self {
        let family = if zh {
            w!("Microsoft YaHei UI")
        } else {
            w!("Segoe UI")
        };
        let font = |height, weight| {
            CreateFontW(-px(height), 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 5, 0, family)
        };
        Self {
            title: font(26, 700),
            strong: font(15, 600),
            body: font(15, 400),
            small: font(14, 400),
        }
    }
    unsafe fn delete(self) {
        for h in [self.title, self.strong, self.body, self.small] {
            DeleteObject(h);
        }
    }
}

// NSIS invokes the plug-in once on its sole wizard thread. All callbacks run on
// that thread. Copy the handles before calling Win32 (which may re-enter).
static mut DPI: i32 = 96;
static mut ZH: bool = false;
static mut FONTS: Fonts = Fonts {
    title: null_mut(),
    strong: null_mut(),
    body: null_mut(),
    small: null_mut(),
};
static mut PAGE: HWND = null_mut();

fn px(n: i32) -> i32 {
    unsafe { (n * DPI + 48) / 96 }
}

unsafe fn copy(h: HWND, zh: PCWSTR, en: PCWSTR) {
    SetWindowTextW(h, if ZH { zh } else { en });
}
unsafe fn at(h: HWND, x: i32, y: i32, w: i32, height: i32, font: HFONT) {
    if h.is_null() {
        return;
    }
    if !font.is_null() {
        SendMessageW(h, WM_SETFONT, font as _, 0);
    }
    SetWindowPos(
        h,
        null_mut(),
        px(x),
        px(y),
        px(w),
        px(height),
        SWP_NOACTIVATE | SWP_NOZORDER,
    );
}
unsafe fn item(p: HWND, id: i32, x: i32, y: i32, w: i32, height: i32, font: HFONT) -> HWND {
    let h = GetDlgItem(p, id);
    at(h, x, y, w, height, font);
    h
}
unsafe fn label(p: HWND, id: i32) -> HWND {
    let h = GetDlgItem(p, id);
    if !h.is_null() {
        return h;
    }
    CreateWindowExW(
        0,
        w!("Static"),
        w!(""),
        WS_CHILD | WS_VISIBLE,
        0,
        0,
        0,
        0,
        p,
        id as HMENU,
        null_mut(),
        null(),
    )
}
unsafe fn bitmap(parent: HWND, id: i32, x: i32, y: i32, w: i32, h: i32) {
    let obj = label(parent, id);
    SetWindowSubclass(obj, Some(paint::graphic), STYLE_ID, id as _);
    at(obj, x, y, w, h, null_mut());
}
unsafe fn button(p: HWND, id: i32, x: i32, y: i32, width: i32, height: i32) {
    let h = item(
        p,
        id,
        x,
        y,
        width,
        height,
        if id == 1 { FONTS.strong } else { FONTS.body },
    );
    if !h.is_null() {
        SetWindowSubclass(h, Some(paint::button), STYLE_ID, id as _);
    }
}
unsafe fn is_button(h: HWND) -> bool {
    let mut name = [0u16; 16];
    GetClassNameW(h, name.as_mut_ptr(), 16) == 6 && name[0] == b'B' as u16
}
// Keep the primary action reachable on small high-density screens, including
// when Windows moves the wizard onto a monitor with a different taskbar.
unsafe fn fit_dpi(root: HWND) -> i32 {
    let natural = GetDpiForWindow(root).max(96) as i32;
    let mut area = MONITORINFO {
        cbSize: core::mem::size_of::<MONITORINFO>() as _,
        ..zeroed()
    };
    if GetMonitorInfoW(MonitorFromWindow(root, MONITOR_DEFAULTTONEAREST), &mut area) == 0 {
        return natural;
    }
    let r = area.rcWork;
    let limit_x = (r.right - r.left) * 96 / (WIDTH + 20);
    let limit_y = (r.bottom - r.top) * 96 / (HEIGHT + 48);
    natural.min(limit_x).min(limit_y).max(72)
}

unsafe fn size_wizard(root: HWND, initial: bool) {
    let mut outer = RECT::default();
    let mut inner = RECT::default();
    GetWindowRect(root, &mut outer);
    GetClientRect(root, &mut inner);
    let dw = px(WIDTH) - inner.right;
    let dh = px(HEIGHT) - inner.bottom;
    let mut work = outer;
    let monitor = MonitorFromWindow(root, MONITOR_DEFAULTTONEAREST);
    let mut info = MONITORINFO {
        cbSize: core::mem::size_of::<MONITORINFO>() as _,
        ..zeroed()
    };
    if GetMonitorInfoW(monitor, &mut info) != 0 {
        work = info.rcWork;
    }
    let mut x = outer.left;
    let mut y = outer.top;
    let width = outer.right - x + dw;
    let height = outer.bottom - y + dh;
    if initial {
        x = (work.left + work.right - width) / 2;
        y = (work.top + work.bottom - height) / 2;
    }
    x = x.min(work.right - width).max(work.left);
    y = y.min(work.bottom - height).max(work.top);
    SetWindowPos(
        root,
        null_mut(),
        x,
        y,
        width,
        height,
        SWP_NOACTIVATE | SWP_NOZORDER,
    );

    // Keep the original MUI header and page anchors. NSIS continues to own
    // their text, validation, tab order, navigation and all installation actions.
    for id in [1028, 1256, 1034, 1035, 1036, 1045, 1039, 1046] {
        item(root, id, -10, -10, 0, 0, null_mut());
    }
    item(root, 1044, X, 32, COL, 298, null_mut());
    item(root, 1018, X, 111, COL, 219, null_mut());
    item(root, 1037, X, 32, COL, 41, FONTS.title);
    item(root, 1038, X, 82, COL, 25, FONTS.small);
    bitmap(root, ART, 0, 0, PANEL, HEIGHT);
    bitmap(root, SEPARATOR, X, 339, COL, 1);
    button(root, 1, WIDTH - 36 - 120, 360, 120, 44);
    button(root, 2, WIDTH - 36 - 120 - 12 - 82, 360, 82, 44);
    button(root, 3, X, 360, 94, 44);
    RedrawWindow(
        root,
        null(),
        null_mut(),
        RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN,
    );
}
unsafe fn features(p: HWND) {
    let rows = [
        (
            w!("视频下载"),
            w!("Video downloads"),
            w!("支持多平台链接和批量下载"),
            w!("Save videos from multiple sites at once"),
        ),
        (
            w!("格式转换"),
            w!("Format conversion"),
            w!("在本机转换视频、音频和字幕"),
            w!("Convert video, audio and subtitles locally"),
        ),
        (
            w!("AI 总结"),
            w!("AI summaries"),
            w!("提取视频要点，整理到知识库"),
            w!("Save key points to your library"),
        ),
    ];
    for (i, (title, en, desc, en_desc)) in rows.into_iter().enumerate() {
        let y = 107 + 65 * i as i32;
        let id = FIRST_FEATURE + 3 * i as i32;
        bitmap(p, id, 0, y + 3, 40, 40);
        let main = label(p, id + 1);
        let text = label(p, id + 2);
        copy(main, title, en);
        copy(text, desc, en_desc);
        at(main, 55, y, COL - 55, 23, FONTS.strong);
        at(text, 55, y + 24, COL - 55, 23, FONTS.small);
    }
}

unsafe fn layout(root: HWND, p: HWND) {
    let f = FONTS;
    let has = |id| !GetDlgItem(p, id).is_null();
    let header = GetDlgItem(root, 1037);
    let sub = GetDlgItem(root, 1038);
    let mut fields = [null_mut(); 8];
    let mut count = 0usize;
    let mut child = GetWindow(p, GW_CHILD);
    let mut full = false;
    while !child.is_null() && count < fields.len() {
        let style = GetWindowLongW(child, GWL_STYLE);
        if GetDlgCtrlID(child) < ART {
            if style & 31 == 14 && !is_button(child) {
                full = true;
                ShowWindow(child, SW_HIDE); // standard wizard bitmap
            } else {
                fields[count] = child;
                count += 1;
            }
        }
        child = GetWindow(child, GW_HWNDNEXT);
    }
    if full && count >= 2 {
        at(p, X, 32, COL, 298, null_mut());
        let title = fields[0];
        let desc = fields[1];
        at(title, 0, 0, COL, 43, f.title);
        at(desc, 0, 49, COL, if count > 2 { 64 } else { 32 }, f.body);
        if count > 2 {
            for i in [2, 3] {
                let button = GetDlgItem(root, i);
                if IsWindowEnabled(button) == 0 {
                    ShowWindow(button, SW_HIDE);
                }
            }
            for (i, option) in fields[2..count].iter().enumerate() {
                at(*option, 0, 126 + i as i32 * 42, COL, 36, f.body);
            }
        } else {
            features(p);
        }
        return;
    }
    at(p, X, 111, COL, 219, null_mut());
    at(header, X, 32, COL, 41, f.title);
    at(sub, X, 82, COL, 25, f.small);
    if has(1019) {
        copy(header, w!("选择安装位置"), w!("Installation folder"));
        copy(
            sub,
            w!("仅为当前 Windows 用户安装。"),
            w!("Install for the current Windows user."),
        );
        ShowWindow(GetDlgItem(p, 1006), SW_HIDE);
        ShowWindow(GetDlgItem(p, 1020), SW_HIDE);
        let name = label(p, HINT);
        copy(name, w!("安装文件夹"), w!("Destination"));
        at(name, 0, 24, COL - 90, 25, f.strong);
        let edit = GetDlgItem(p, 1019);
        SetWindowLongW(
            edit,
            GWL_EXSTYLE,
            GetWindowLongW(edit, GWL_EXSTYLE) & !(WS_EX_CLIENTEDGE as i32),
        );
        SetWindowLongW(
            edit,
            GWL_STYLE,
            GetWindowLongW(edit, GWL_STYLE) & !(WS_BORDER as i32),
        );
        at(edit, 12, 73, COL - 24, 23, f.small);
        SendMessageW(edit, 0x00b1, 0, 0); // EM_SETSEL, show the whole default folder without a selection
        SetWindowSubclass(edit, Some(paint::field), STYLE_ID, 0);
        bitmap(p, FRAME, 0, 61, COL, 44);
        let border = GetDlgItem(p, FRAME);
        SetWindowPos(
            border,
            HWND_BOTTOM,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        );
        button(p, 1001, COL - 86, 16, 86, 36);
        item(p, 1023, 0, 128, COL, 25, f.small);
        item(p, 1024, 0, 156, COL, 25, f.small);
        copy(GetDlgItem(root, 1), w!("安装(&I)"), w!("&Install"));
    } else if has(1004) {
        item(p, 1006, 0, 12, COL, 28, f.small);
        let bar = item(p, 1004, 0, 49, COL, 9, null_mut());
        SetWindowSubclass(bar, Some(paint::progress), STYLE_ID, 0);
        button(p, 1027, 0, 78, 132, 37);
        item(p, 1016, 0, 74, COL, 136, f.small);
    } else if has(1029) {
        copy(header, w!("卸载轻存"), w!("Uninstall LiteSave"));
        copy(
            sub,
            w!("请确认要移除的程序和数据。"),
            w!("Review the application and data to remove."),
        );
        ShowWindow(GetDlgItem(p, 1006), SW_HIDE);
        item(p, 1029, 0, 18, COL, 25, f.strong);
        item(p, 1000, 0, 54, COL, 28, f.small);
        for h in &fields[..count] {
            if is_button(*h) {
                at(*h, 0, 106, COL, 62, f.small);
            }
        }
    } else if count == 3 && is_button(fields[1]) && is_button(fields[2]) {
        // Tauri's reinstall page changes its advice based on version comparison.
        // Never rewrite its choices or change which option the user selected.
        caption_fit(header);
        at(sub, X, 78, COL, 45, f.small);
        at(p, X, 125, COL, 212, null_mut());
        at(fields[0], 0, 0, COL, 93, f.small);
        at(fields[1], 0, 99, COL, 42, f.body);
        at(fields[2], 0, 147, COL, 48, f.body);
    } else {
        caption_fit(header);
    }
}
unsafe fn caption_fit(header: HWND) {
    if GetWindowTextLengthW(header) > 24 {
        let font = FONTS.strong;
        SendMessageW(header, WM_SETFONT, font as _, 0);
    }
}

unsafe fn attach_page(root: HWND, force: bool) {
    let p = FindWindowExW(root, null_mut(), w!("#32770"), null());
    if p.is_null() || GetWindow(p, GW_CHILD).is_null() {
        SetTimer(root, WAIT_FOR_PAGE, 35, None);
        return;
    }
    KillTimer(root, WAIT_FOR_PAGE);
    if !force && p == PAGE {
        return;
    }
    PAGE = p;
    SetWindowSubclass(p, Some(page_proc), STYLE_ID, root as _);
    layout(root, p);
    RedrawWindow(
        root,
        null(),
        null_mut(),
        RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN,
    );
}

unsafe extern "system" fn page_proc(
    p: HWND,
    msg: u32,
    wp: WPARAM,
    lp: LPARAM,
    id: usize,
    root: usize,
) -> LRESULT {
    match msg {
        WM_CTLCOLORDLG | WM_CTLCOLORSTATIC | WM_CTLCOLORBTN => return paint::colors(msg, wp, lp),
        WM_NCDESTROY => {
            RemoveWindowSubclass(p, Some(page_proc), id);
            if p == PAGE {
                PAGE = null_mut();
            }
            PostMessageW(root as HWND, LAYOUT, 0, 0);
        }
        _ => {}
    }
    DefSubclassProc(p, msg, wp, lp)
}

unsafe extern "system" fn wizard(
    root: HWND,
    msg: u32,
    wp: WPARAM,
    lp: LPARAM,
    id: usize,
    _: usize,
) -> LRESULT {
    match msg {
        WM_CTLCOLORDLG | WM_CTLCOLORSTATIC | WM_CTLCOLORBTN => return paint::colors(msg, wp, lp),
        LAYOUT => {
            attach_page(root, false);
            return 0;
        }
        WM_TIMER if wp == WAIT_FOR_PAGE => {
            attach_page(root, false);
            return 0;
        }
        WM_PARENTNOTIFY if wp & 0xffff == WM_CREATE as usize => {
            PostMessageW(root, LAYOUT, 0, 0);
        }
        WM_DPICHANGED => {
            let result = DefSubclassProc(root, msg, wp, lp);
            let old = FONTS;
            DPI = fit_dpi(root);
            FONTS = Fonts::create(ZH);
            size_wizard(root, false);
            attach_page(root, true);
            old.delete();
            return result;
        }
        WM_NCDESTROY => {
            KillTimer(root, WAIT_FOR_PAGE);
            RemoveWindowSubclass(root, Some(wizard), id);
            FONTS.delete();
        }
        _ => {}
    }
    DefSubclassProc(root, msg, wp, lp)
}

/// Standard x86 Unicode NSIS plug-in ABI. The hook saves the language ID in $0.
///
/// # Safety
/// NSIS must call this once on the UI thread, with a live dialog and a readable
/// variable block of at least `size` UTF-16 units. The hook uses /NOUNLOAD so the
/// window procedures remain valid until all the controls have been destroyed.
#[no_mangle]
pub unsafe extern "C" fn Style(root: HWND, size: i32, vars: *const u16, _: *mut u8, _: *mut u8) {
    if root.is_null() || vars.is_null() || size < 5 {
        return;
    }
    let mut contrast = HIGHCONTRASTW {
        cbSize: core::mem::size_of::<HIGHCONTRASTW>() as _,
        ..zeroed()
    };
    SystemParametersInfoW(
        SPI_GETHIGHCONTRAST,
        contrast.cbSize,
        (&mut contrast as *mut HIGHCONTRASTW).cast(),
        0,
    );
    if contrast.dwFlags & 1 != 0 {
        return;
    } // retain the system high contrast controls
    ZH = core::slice::from_raw_parts(vars, 4) == [50, 48, 53, 50]; // LANG_SIMPCHINESE = 2052
    DPI = fit_dpi(root);
    if SetWindowSubclass(root, Some(wizard), STYLE_ID, 0) == 0 {
        return;
    }
    FONTS = Fonts::create(ZH);
    size_wizard(root, true);
    PostMessageW(root, LAYOUT, 0, 0);
}
