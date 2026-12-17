use super::*;

static LAKE: &[u8; 496 * 848 * 3] = include_bytes!("../target/installer/lake.bgr");
static ICONS: &[u8; 120 * 360 * 3] = include_bytes!("../target/installer/features.bgr");

pub unsafe fn colors(msg: u32, wp: WPARAM, lp: LPARAM) -> LRESULT {
    let dc = wp as HDC;
    let h = lp as HWND;
    let font = if msg == WM_CTLCOLORSTATIC {
        SendMessageW(h, WM_GETFONT, 0, 0) as HFONT
    } else {
        null_mut()
    };
    SetTextColor(
        dc,
        if font == FONTS.title || font == FONTS.strong || msg == WM_CTLCOLORBTN {
            INK
        } else {
            MUTED
        },
    );
    SetBkColor(dc, WHITE);
    GetStockObject(WHITE_BRUSH) as _
}

// Paint to a memory DC so hovering, tabbing and pressing never erase the text.
unsafe fn render(h: HWND, msg: u32, wp: WPARAM, draw: impl FnOnce(HDC, RECT)) {
    let mut ps = PAINTSTRUCT::default();
    let target = if msg == WM_PAINT {
        BeginPaint(h, &mut ps)
    } else {
        wp as HDC
    };
    if target.is_null() {
        return;
    }
    let mut r = RECT::default();
    GetClientRect(h, &mut r);
    let dc = CreateCompatibleDC(target);
    let surface = CreateCompatibleBitmap(target, r.right, r.bottom);
    let old = SelectObject(dc, surface);
    FillRect(dc, &r, GetStockObject(WHITE_BRUSH));
    draw(dc, r);
    let saved = SaveDC(target);
    if GetDlgCtrlID(h) == FRAME {
        ExcludeClipRect(target, px(8), px(7), r.right - px(8), r.bottom - px(7));
    }
    BitBlt(target, 0, 0, r.right, r.bottom, dc, 0, 0, SRCCOPY);
    RestoreDC(target, saved);
    SelectObject(dc, old);
    DeleteObject(surface);
    DeleteDC(dc);
    if msg == WM_PAINT {
        EndPaint(h, &ps);
    }
}

unsafe fn art(dc: HDC, r: RECT, bytes: &[u8], width: i32, height: i32) {
    let info = BITMAPINFO {
        bmiHeader: BITMAPINFOHEADER {
            biSize: core::mem::size_of::<BITMAPINFOHEADER>() as u32,
            biWidth: width,
            biHeight: -height,
            biPlanes: 1,
            biBitCount: 24,
            ..zeroed()
        },
        ..zeroed()
    };
    SetStretchBltMode(dc, HALFTONE);
    SetBrushOrgEx(dc, 0, 0, null_mut());
    StretchDIBits(
        dc,
        0,
        0,
        r.right,
        r.bottom,
        0,
        0,
        width,
        height,
        bytes.as_ptr().cast(),
        &info,
        DIB_RGB_COLORS,
        SRCCOPY,
    );
}

pub unsafe extern "system" fn graphic(
    h: HWND,
    msg: u32,
    wp: WPARAM,
    lp: LPARAM,
    id: usize,
    data: usize,
) -> LRESULT {
    match msg {
        WM_NCDESTROY => {
            RemoveWindowSubclass(h, Some(graphic), id);
        }
        WM_ERASEBKGND => return 1,
        WM_PAINT | WM_PRINTCLIENT => {
            render(h, msg, wp, |dc, r| match data as i32 {
                ART => art(dc, r, LAKE, 496, 848),
                SEPARATOR => {
                    SetDCBrushColor(dc, 0xf4eae2);
                    FillRect(dc, &r, GetStockObject(DC_BRUSH));
                }
                FRAME => {
                    let focused = GetFocus() == GetDlgItem(GetParent(h), 1019);
                    let color = if focused { BLUE } else { 0xe9deda };
                    SelectObject(dc, GetStockObject(HOLLOW_BRUSH));
                    SelectObject(dc, GetStockObject(DC_PEN));
                    SetDCPenColor(dc, color);
                    RoundRect(dc, 0, 0, r.right, r.bottom, px(15), px(15));
                }
                n => {
                    let row = (n - FIRST_FEATURE) / 3;
                    if (0..3).contains(&row) {
                        art(dc, r, &ICONS[row as usize * 120 * 120 * 3..], 120, 120);
                    }
                }
            });
            return 0;
        }
        _ => {}
    }
    DefSubclassProc(h, msg, wp, lp)
}

unsafe fn rounded(dc: HDC, r: RECT, border: u32, fill: u32, gap: i32) {
    let brush = SelectObject(dc, GetStockObject(DC_BRUSH));
    let pen = SelectObject(dc, GetStockObject(DC_PEN));
    SetDCPenColor(dc, border);
    SetDCBrushColor(dc, fill);
    RoundRect(dc, gap, gap, r.right - gap, r.bottom - gap, px(17), px(17));
    SelectObject(dc, brush);
    SelectObject(dc, pen);
}

unsafe fn caption(h: HWND, dc: HDC, mut r: RECT, fill: u32) {
    let mut buffer = core::mem::MaybeUninit::<[u16; 128]>::uninit();
    let ptr = buffer.as_mut_ptr().cast::<u16>();
    let len = GetWindowTextW(h, ptr, 128).max(0) as usize;
    let raw = core::slice::from_raw_parts_mut(ptr, len);
    let show_keys = SendMessageW(h, WM_QUERYUISTATE, 0, 0) & 2 == 0;
    let mut p = 0;
    let mut i = 0;
    while i < len {
        if !show_keys && i + 3 < len && raw[i] == 40 && raw[i + 1] == 38 && raw[i + 3] == 41 {
            i += 4;
            continue;
        }
        if !matches!(raw[i], 60 | 62) && (show_keys || raw[i] != 38) && (p > 0 || raw[i] != 32) {
            raw[p] = raw[i];
            p += 1;
        }
        i += 1;
    }
    while p > 0 && raw[p - 1] == 32 {
        p -= 1;
    }
    let old = SelectObject(dc, SendMessageW(h, WM_GETFONT, 0, 0) as HFONT);
    SetBkMode(dc, TRANSPARENT as _);
    SetTextColor(dc, fill);
    DrawTextW(
        dc,
        raw.as_ptr(),
        p as i32,
        &mut r,
        DT_CENTER | DT_VCENTER | DT_SINGLELINE,
    );
    SelectObject(dc, old);
}

pub unsafe extern "system" fn button(
    h: HWND,
    msg: u32,
    wp: WPARAM,
    lp: LPARAM,
    id: usize,
    data: usize,
) -> LRESULT {
    match msg {
        WM_ERASEBKGND => return 1,
        WM_PAINT | WM_PRINTCLIENT => {
            render(h, msg, wp, |dc, r| {
                let disabled = IsWindowEnabled(h) == 0;
                let state = SendMessageW(h, BM_GETSTATE, 0, 0) as u32;
                let hot = state & BST_HOT != 0;
                let down = state & BST_PUSHED != 0;
                let focused = GetFocus() == h && SendMessageW(h, WM_QUERYUISTATE, 0, 0) & 1 == 0;
                let primary = data == 1;
                let (bg, fg, line) = if disabled {
                    (0xf9f6f3, 0xab998e, 0xf9f6f3)
                } else if primary {
                    let c = if down {
                        0xac401a
                    } else if hot {
                        0xd34f1e
                    } else {
                        BLUE
                    };
                    (c, WHITE, c)
                } else {
                    let c = if down {
                        0xffe6d4
                    } else if hot {
                        0xfff5ee
                    } else {
                        WHITE
                    };
                    (
                        c,
                        if hot { BLUE } else { INK },
                        if hot { 0xf6bd98 } else { 0xe9deda },
                    )
                };
                if focused {
                    rounded(dc, r, BLUE, WHITE, 0);
                }
                rounded(dc, r, line, bg, px(2));
                caption(h, dc, r, fg);
            });
            return 0;
        }
        WM_SETCURSOR if IsWindowEnabled(h) != 0 => {
            SetCursor(LoadCursorW(null_mut(), IDC_HAND));
            return 1;
        }
        WM_SETTEXT | WM_ENABLE | WM_UPDATEUISTATE | WM_SETFOCUS | WM_KILLFOCUS | BM_SETSTATE
        | WM_MOUSELEAVE => {
            let out = DefSubclassProc(h, msg, wp, lp);
            InvalidateRect(h, null(), 0);
            return out;
        }
        WM_NCDESTROY => {
            RemoveWindowSubclass(h, Some(button), id);
        }
        _ => {}
    }
    DefSubclassProc(h, msg, wp, lp)
}

pub unsafe extern "system" fn field(
    h: HWND,
    msg: u32,
    wp: WPARAM,
    lp: LPARAM,
    id: usize,
    _: usize,
) -> LRESULT {
    match msg {
        WM_SETFOCUS | WM_KILLFOCUS => {
            let border = GetDlgItem(GetParent(h), FRAME);
            if !border.is_null() {
                InvalidateRect(border, null(), 0);
            }
        }
        WM_NCDESTROY => {
            RemoveWindowSubclass(h, Some(field), id);
        }
        _ => {}
    }
    DefSubclassProc(h, msg, wp, lp)
}

pub unsafe extern "system" fn progress(
    h: HWND,
    msg: u32,
    wp: WPARAM,
    lp: LPARAM,
    id: usize,
    _: usize,
) -> LRESULT {
    use windows_sys::Win32::UI::Controls::{
        PBM_DELTAPOS, PBM_GETPOS, PBM_GETRANGE, PBM_SETPOS, PBM_STEPIT,
    };
    match msg {
        WM_ERASEBKGND => return 1,
        WM_PAINT | WM_PRINTCLIENT => {
            let max = SendMessageW(h, PBM_GETRANGE, 0, 0).max(1);
            let value = SendMessageW(h, PBM_GETPOS, 0, 0).clamp(0, max);
            render(h, msg, wp, |dc, r| {
                let light = 0xf8efe9;
                rounded(dc, r, light, light, 0);
                use windows_sys::Win32::System::WindowsProgramming::MulDiv;
                let width = MulDiv(value as i32, r.right, max as i32);
                if width > 0 {
                    rounded(dc, RECT { right: width, ..r }, BLUE, BLUE, 0);
                }
            });
            return 0;
        }
        PBM_SETPOS | PBM_DELTAPOS | PBM_STEPIT => {
            let result = DefSubclassProc(h, msg, wp, lp);
            InvalidateRect(h, null(), 0);
            return result;
        }
        WM_NCDESTROY => {
            RemoveWindowSubclass(h, Some(progress), id);
        }
        _ => {}
    }
    DefSubclassProc(h, msg, wp, lp)
}
