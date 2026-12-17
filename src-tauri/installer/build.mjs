// Only bundled on Windows. The 32-bit plug-in runs in NSIS, not in the x64 application.
import { execFileSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'

if (process.platform === 'win32') {
  const target = 'i686-pc-windows-msvc'
  const libdir = (...args) =>
    execFileSync('rustc', ['--print', 'target-libdir', ...args], { encoding: 'utf8' }).trim()
  if (!existsSync(libdir('--target', target))) {
    throw new Error('Missing 32-bit Rust target for NSIS. Run rustup target add ' + target)
  }
  const linker = resolve(libdir(), '../bin/rust-lld.exe')
  const env = { ...process.env }
  if (existsSync(linker)) env.CARGO_TARGET_I686_PC_WINDOWS_MSVC_LINKER ??= linker
  await import('./art.mjs')
  execFileSync(
    'cargo',
    [
      'rustc',
      '--release',
      '--locked',
      '--target',
      target,
      '--target-dir',
      resolve(import.meta.dirname, '../target/installer'),
      '--manifest-path',
      resolve(import.meta.dirname, 'Cargo.toml'),
      '--',
      '-C',
      'link-arg=/noentry',
      '-C',
      'link-arg=/nodefaultlib',
    ],
    { stdio: 'inherit', env },
  )
}
