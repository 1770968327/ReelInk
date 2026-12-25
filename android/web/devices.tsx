import { useEffect, useRef, useState } from 'react'
import {
  Check,
  ChevronDown,
  ClipboardPaste,
  Image,
  Link2,
  LoaderCircle,
  Monitor,
  Network,
  ScanLine,
  ShieldCheck,
  Smartphone,
  Unplug,
  WifiOff,
} from 'lucide-react'
import { call, describeError } from './bridge'
import { Row, Sheet } from './ui'
import { Input } from './aiSettings'

export type Device = { paired: boolean; id?: string; host?: string; port?: number }
type Pending = { host: string; check: string }
export function DeviceButton({ remote, open }: { remote: boolean; open: () => void }) {
  const Icon = remote ? Monitor : Smartphone
  return (
    <button aria-label="切换设备" className={'device' + (remote ? ' device-remote' : '')} onClick={open}>
      <Icon />
      {remote ? '电脑' : '本机'}
      <ChevronDown />
    </button>
  )
}

export function Devices({
  remote,
  device,
  setDevice,
  choose,
  close,
  toast,
}: {
  remote: boolean
  device: Device
  setDevice: (dev: Device) => void
  choose: (pc: boolean) => void
  close: () => void
  toast: (s: string) => void
}) {
  const [pair, show] = useState(false)
  const [pending, check] = useState<Pending>()
  const [editing, edit] = useState(false)
  const [host, changeHost] = useState(device.host || '')
  const [port, changePort] = useState(String(device.port || 24682))
  const [confirm, ask] = useState(false)
  const [busy, wait] = useState('')
  const [code, enter] = useState('')
  const [error, fail] = useState('')
  const alive = useRef(true)
  const paired = device.paired
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  useEffect(() => {
    if (!pending) return
    let cancelled = false,
      id: number
    const poll = async () => {
      if (cancelled) return
      try {
        const value = await call<Device>('pc.check')
        if (value.paired) {
          setDevice(value)
          if (!cancelled) {
            choose(true)
            toast('已连接电脑')
          }
        } else if (!cancelled) id = window.setTimeout(poll, 1450)
      } catch (e) {
        if (!cancelled) {
          check(undefined)
          fail(describeError(e))
        }
      }
    }
    id = window.setTimeout(poll, 900)
    return () => {
      cancelled = true
      clearTimeout(id)
    }
  }, [pending])
  function back() {
    if (busy) return
    fail('')
    if (pending) {
      void call('pc.cancel').catch(() => {})
      check(undefined)
    } else if (editing) edit(false)
    else if (confirm) ask(false)
    else if (pair) show(false)
    else close()
  }
  async function run(action: string) {
    if (busy) return
    fail('')
    wait(action)
    try {
      if (action === 'pc.unpair' || action === 'pc.forget') {
        const next = await call<Device>(action)
        setDevice(next)
        choose(false)
        toast(action === 'pc.forget' ? '已在手机上移除配对信息' : '已解除配对')
      } else if (action === 'pc.change') {
        if (!/^\d{4,5}$/.test(port)) throw new Error('请核对电脑上的端口。')
        const value = await call<Device>('pc.change', { host: host.trim(), port: Number(port) })
        setDevice(value)
        choose(true)
        toast('已验证电脑，连接地址已更新')
      } else if (action === 'paste') {
        const pasted = await call<string>('paste')
        if (!pasted?.trim()) throw new Error('剪贴板里没有配对码。')
        enter(pasted.trim().slice(0, 200))
      } else {
        const raw = action === 'pc.pair' ? code : await call<string | null>(action)
        if (!raw || !alive.current) return
        const info = await call<Pending>('pc.pair', { code: raw.trim() })
        enter('')
        if (alive.current) check(info)
        else void call('pc.cancel')
      }
    } catch (e) {
      fail(describeError(e))
    } finally {
      wait('')
    }
  }
  return (
    <Sheet
      title={
        pending
          ? '核对数字'
          : pair
            ? '连接电脑'
            : confirm
              ? '解除配对'
              : editing
                ? '更改电脑地址'
                : '选择处理设备'
      }
      close={back}
    >
      {pending ? (
        <div className="pair-number">
          <ShieldCheck />
          <p>请确认电脑显示相同的数字</p>
          <b>{pending.check}</b>
          <small>{pending.host} · 等待电脑确认</small>
          <button className="secondary" onClick={back}>
            取消申请
          </button>
        </div>
      ) : editing ? (
        <div className="stack">
          <p className="hint">
            两端接入同一可信局域网或私人 VPN，在电脑「设置 →
            手机」中选择并开启新地址，再填入下方。无需重新配对。
          </p>
          <Input
            label="电脑 IPv4 地址"
            value={host}
            onChange={changeHost}
            max={15}
            placeholder="192.168.1.28"
          />
          <label className="input-label">
            端口
            <input
              type="text"
              inputMode="numeric"
              value={port}
              maxLength={5}
              onChange={(e) => changePort(e.target.value)}
            />
          </label>
          <p className="hint">
            仅支持内网地址和 100.64.0.0/10 专用网络。需自行连接 VPN，请勿把端口映射到公网。
          </p>
          <button
            className="primary"
            disabled={!!busy || !host.trim() || !port}
            onClick={() => run('pc.change')}
          >
            {busy ? <LoaderCircle className="spin" /> : <ShieldCheck />}验证并连接
          </button>
        </div>
      ) : confirm ? (
        <div className="stack">
          <p>与 {device.host} 解除配对？</p>
          <p className="hint">手机和电脑上的文件、任务与笔记都会保留。再次连接需要重新扫码。</p>
          <button className="primary red" disabled={!!busy} onClick={() => run('pc.unpair')}>
            在两端解除配对
          </button>
          <p className="hint">如果电脑已离线，可以只移除手机上的凭据。之后请在电脑端解绑这台手机。</p>
          <button className="subtle" disabled={!!busy} onClick={() => run('pc.forget')}>
            <WifiOff />
            仅在手机上移除
          </button>
        </div>
      ) : pair ? (
        <div className="pair-form">
          <ol>
            <li>将手机和电脑接入同一个可信网络。</li>
            <li>在电脑轻存 2.1 或更新版打开「设置 → 手机」，选择电脑地址，开启手机连接。</li>
            <li>点击「生成配对码」，在这里扫码。</li>
          </ol>
          <button className="primary" disabled={!!busy} onClick={() => run('pc.scan')}>
            <ScanLine />
            扫描配对二维码
          </button>
          <div className="tools">
            <button className="link" disabled={!!busy} onClick={() => run('pc.image')}>
              <Image />
              从相册识别
            </button>
            <button className="link" disabled={!!busy} onClick={() => run('paste')}>
              <ClipboardPaste />
              粘贴配对码
            </button>
          </div>
          <div className="paste">
            <textarea
              aria-label="配对码"
              value={code}
              maxLength={200}
              rows={3}
              autoComplete="off"
              autoCapitalize="off"
              spellCheck={false}
              autoCorrect="off"
              placeholder="也可粘贴电脑上复制的完整配对码"
              onChange={(e) => enter(e.target.value)}
            />
          </div>
          <button className="secondary" disabled={!!busy || !code.trim()} onClick={() => run('pc.pair')}>
            {busy ? <LoaderCircle className="spin" /> : <Link2 />}申请配对
          </button>
          <p className="hint">
            只扫描本人电脑上显示的配对码。轻存在手机上识别二维码。配对时电脑会看到本机型号。
          </p>
        </div>
      ) : (
        <>
          <Row
            title="本机"
            icon={Smartphone}
            body="在手机上处理，保存到手机"
            onClick={() => choose(false)}
            extra={!remote ? <Check /> : undefined}
          />
          <Row
            title={paired ? '电脑' : '连接电脑'}
            icon={Monitor}
            body={paired ? device.host + ' · 在电脑上处理，保存到电脑' : '扫码配对，远程下载、转换和文件互传'}
            onClick={() => (paired ? choose(true) : show(true))}
            extra={remote ? <Check /> : undefined}
          />
          {paired && (
            <Row title="更改电脑地址" icon={Network} body="局域网或私人 VPN" onClick={() => edit(true)} />
          )}
          {paired && <Row title="解除配对" icon={Unplug} danger onClick={() => ask(true)} />}
          <p className="hint">
            切换设备不会中断已提交的任务。电脑模式使用电脑端的引擎和网络，手机上的密钥与 Cookie 不会同步。
          </p>
        </>
      )}
      {error && (
        <p className="err" role="alert">
          {error}
        </p>
      )}
    </Sheet>
  )
}
