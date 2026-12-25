import { useCallback, useEffect, useRef, useState } from 'react'
import { Check, Copy, QrCode, RefreshCw, ShieldCheck, Smartphone, Unplug } from 'lucide-react'
import { call, copyText } from './api'
import { date, message } from './model'
import { Select, Switch } from './control'
import './phone.css'

type Device = { id: string; label: string; created: number; ai: boolean }
type View = {
  enabled: boolean
  addresses: string[]
  host?: string
  port: number
  devices: Device[]
  invitation?: { code: string; qr: { size: number; path: string }; seconds: number }
  pending?: { id: string; check: string; label: string; seconds: number }
}

export function PhonePanel({ indicate }: { indicate: (enabled: boolean) => void }) {
  const [view, set] = useState<View>()
  const [host, select] = useState('')
  const [port, changePort] = useState('24682')
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  const [copy, copied] = useState(false)
  const [grant, setGrant] = useState('')
  const [revoke, confirm] = useState('')
  const writing = useRef(false)
  const request = useRef(0)
  const live = useRef(false)
  const temporary = useRef(false)
  const update = useCallback(
    async (op: string, payload: object = {}) => {
      const poll = op === 'status'
      if (writing.current) return
      if (!poll) {
        writing.current = true
        wait(true)
        fail('')
        copied(false)
      }
      const id = ++request.current
      try {
        const next = await call<View>('phone.' + op, payload)
        if (request.current !== id) return
        indicate(next.enabled)
        temporary.current = !!next.pending || !!next.invitation
        if (!live.current) {
          if (temporary.current) void call('phone.dismiss').catch(() => {})
          return
        }
        set(next)
        select((prev) => next.host || (next.addresses.includes(prev) ? prev : next.addresses[0]) || '')
        if (next.enabled) changePort(String(next.port))
        if (op === 'revoke' || op === 'analysis') {
          confirm('')
          setGrant('')
        }
      } catch (e) {
        if (id === request.current) fail(message(e))
      } finally {
        if (!poll) {
          writing.current = false
          wait(false)
        }
      }
    },
    [indicate],
  )
  useEffect(() => {
    live.current = true
    void update('status')
    return () => {
      live.current = false
      if (temporary.current) void call('phone.dismiss').catch(() => {})
    }
  }, [update])
  const active = !!view?.enabled
  useEffect(() => {
    if (!active) return
    const id = window.setInterval(() => {
      if (!document.hidden) void update('status')
    }, 1250)
    return () => window.clearInterval(id)
  }, [active, update])
  const invite = view?.invitation
  const pending = view?.pending
  const valid = host && /^\d+$/.test(port) && Number(port) >= 1024 && Number(port) <= 65535
  function enable(on: boolean) {
    if (busy) return
    if (on && !valid) {
      fail(!host ? '请先连接局域网并刷新地址。' : '端口应为 1024 至 65535 的整数。')
      return
    }
    void update(on ? 'start' : 'stop', on ? { host, port: Number(port) } : {})
  }
  return (
    <div className="prefs settings-scroll phone-panel">
      <div className="setting-line">
        <div>
          <strong>手机连接</strong>
          <p>
            {active
              ? '已开启 · ' + view?.host + ' · 端口 ' + view?.port
              : '仅在影墨运行期间开放，退出后自动关闭。'}
          </p>
        </div>
        <Switch on={active} set={enable} label="手机连接" />
      </div>
      {error && (
        <p className="error-line" role="alert">
          {error}
        </p>
      )}
      {!active ? (
        <div className="phone-address">
          <div className="phone-inputs">
            <Select
              label="电脑网络地址"
              value={host}
              disabled={!view?.addresses.length || busy}
              options={
                view?.addresses.length
                  ? view.addresses.map((v) => ({ value: v, label: v }))
                  : [{ value: '', label: '暂无局域网地址' }]
              }
              change={select}
            />
            <label className="phone-port">
              端口
              <input
                type="text"
                inputMode="numeric"
                maxLength={5}
                value={port}
                onChange={(e) => changePort(e.target.value)}
              />
            </label>
            <button
              type="button"
              className="btn btn--secondary"
              disabled={busy}
              onClick={() => update('status')}
            >
              <RefreshCw size={15} />
              刷新地址
            </button>
          </div>
          <p>两端接入可信局域网或私人 VPN，选择对应的 IPv4 地址。请勿将端口转发至公网。</p>
        </div>
      ) : pending ? (
        <div className="pair-check">
          <span>
            <Smartphone size={18} /> {pending.label} 请求连接
          </span>
          <b>{pending.check}</b>
          <p>与手机显示的六位数字一致时再允许。剩余 {pending.seconds} 秒。</p>
          <p>此设备可以查看下载与转换历史、控制任务、发送文件和取回成品。</p>
          <div className="inline">
            <button
              className="btn btn--secondary"
              disabled={busy}
              onClick={() => update('deny', { id: pending.id })}
            >
              拒绝
            </button>
            <button
              className="btn btn--primary"
              disabled={busy}
              onClick={() => update('approve', { id: pending.id })}
            >
              <ShieldCheck size={16} />
              允许配对
            </button>
          </div>
        </div>
      ) : invite ? (
        <div className="pair-grid">
          <svg
            role="img"
            aria-label="影墨配对二维码"
            viewBox={'0 0 ' + invite.qr.size + ' ' + invite.qr.size}
            shapeRendering="crispEdges"
          >
            <rect width="100%" height="100%" fill="#fff" />
            <path d={invite.qr.path} fill="#060810" />
          </svg>
          <div>
            <strong>打开影墨 Android 扫码</strong>
            <p>点击手机右上角的「本机」，选择「连接电脑」后扫码。</p>
            <p>仅限本次配对，剩余 {invite.seconds} 秒。请勿向他人分享。</p>
            <button
              type="button"
              className="btn btn--secondary"
              onClick={async () => {
                try {
                  await copyText(invite.code)
                  copied(true)
                } catch (e) {
                  fail(message(e))
                }
              }}
            >
              {copy ? <Check size={15} /> : <Copy size={15} />}
              {copy ? '已复制' : '复制配对码'}
            </button>
            <button type="button" className="text-button" disabled={busy} onClick={() => update('dismiss')}>
              取消配对
            </button>
          </div>
        </div>
      ) : (
        <div className="setting-line">
          <div>
            <strong>添加设备</strong>
            <p>生成一次性二维码，用手机扫码并在此确认。</p>
          </div>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => update('invite')}>
            <QrCode size={16} />
            生成配对码
          </button>
        </div>
      )}
      <div className="phone-registered">
        <strong>已配对设备 · {view?.devices.length || 0}</strong>
        {!view?.devices.length && <p>暂无已配对的手机。</p>}
        {view?.devices.map((d) => (
          <div className="setting-line" key={d.id}>
            <div className="phone-detail">
              <strong>{d.label}</strong>
              <p>
                {revoke === d.id
                  ? '将中断此设备的连接，接收的文件仍会保留。'
                  : grant === d.id
                    ? '允许这台手机查看、导入及编辑电脑知识库，使用电脑上的 AI 连接生成笔记和追问，可能产生费用。密钥仅保存在电脑。'
                    : '配对于 ' + date(d.created) + ' · ' + (d.ai ? '已授权 AI 和知识库' : '仅文件与任务')}
              </p>
            </div>
            <div className="phone-options">
              {revoke === d.id || grant === d.id ? (
                <>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => {
                      confirm('')
                      setGrant('')
                    }}
                  >
                    返回
                  </button>
                  {revoke === d.id ? (
                    <button
                      type="button"
                      className="btn btn--secondary"
                      disabled={busy}
                      onClick={() => update('revoke', { id: d.id })}
                    >
                      确认解绑
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn--primary"
                      disabled={busy}
                      onClick={() => update('analysis', { id: d.id, enabled: true })}
                    >
                      确认授权
                    </button>
                  )}
                </>
              ) : (
                <>
                  <button
                    type="button"
                    className="text-button"
                    disabled={busy}
                    onClick={() => {
                      confirm('')
                      if (d.ai) void update('analysis', { id: d.id, enabled: false })
                      else setGrant(d.id)
                    }}
                  >
                    <ShieldCheck size={15} />
                    {d.ai ? '关闭 AI' : '开启 AI'}
                  </button>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => {
                      setGrant('')
                      confirm(d.id)
                    }}
                  >
                    <Unplug size={15} />
                    解除配对
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
      </div>
      <p className="part-tip">
        手机发来的文件保存在当前下载目录的「手机接收」文件夹。关闭连接会中断文件传输，已提交的电脑任务继续处理。
      </p>
    </div>
  )
}
