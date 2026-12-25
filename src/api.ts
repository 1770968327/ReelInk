import { invoke, isTauri } from '@tauri-apps/api/core'
import { open } from '@tauri-apps/plugin-dialog'
import { readText, writeText } from '@tauri-apps/plugin-clipboard-manager'
import { getCurrentWebview } from '@tauri-apps/api/webview'
import { extensions } from './model'

export const desktop = isTauri()
const needDesktop = () => {
  throw Error('请在 LiteSave.exe 桌面窗口中使用此功能。')
}
export async function call<T>(action: string, payload: object = {}): Promise<T> {
  if (!desktop) return needDesktop()
  return invoke<T>('service', { action, payload })
}
export function clipboardText() {
  return desktop ? readText() : navigator.clipboard.readText()
}
export function copyText(text: string) {
  return desktop ? writeText(text) : navigator.clipboard.writeText(text)
}
export async function chooseFolder(title = '选择保存文件夹') {
  if (!desktop) return needDesktop()
  return open({ directory: true, multiple: false, title })
}
export async function chooseCookies() {
  if (!desktop) return needDesktop()
  return open({
    multiple: false,
    title: '选择 Netscape 格式的 Cookie 文件',
    filters: [{ name: 'Cookie 文件', extensions: ['txt', 'cookies'] }],
  })
}
export async function chooseFiles() {
  if (!desktop) return needDesktop()
  return (
    (await open({
      multiple: true,
      title: '选择音视频或字幕文件',
      filters: [{ name: '音视频与字幕', extensions }],
    })) ?? []
  )
}
export async function chooseMaterials() {
  if (!desktop) return needDesktop()
  return (
    (await open({
      multiple: true,
      title: '选择要总结的素材',
      filters: [{ name: '音视频、字幕与文本', extensions: [...extensions, 'txt'] }],
    })) ?? []
  )
}
export async function chooseSubtitle() {
  if (!desktop) return needDesktop()
  return open({
    multiple: false,
    title: '选择随视频分析的字幕',
    filters: [{ name: '字幕或文本', extensions: ['srt', 'vtt', 'ass', 'ssa', 'txt'] }],
  })
}
export async function chooseCli() {
  if (!desktop) return needDesktop()
  return open({
    multiple: false,
    title: '选择 Codex CLI 程序',
    filters: [{ name: 'Codex CLI', extensions: ['exe', 'cmd'] }],
  })
}
export function fileDrop(drop: (paths: string[]) => void, over: (v: boolean) => void) {
  if (!desktop) return () => {}
  const unbind = getCurrentWebview().onDragDropEvent(({ payload }) => {
    over(payload.type === 'enter' || payload.type === 'over')
    if (payload.type === 'drop' && payload.paths.length) drop(payload.paths)
  })
  return () => {
    void unbind.then((f) => f())
  }
}
