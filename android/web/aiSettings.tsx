import { useState } from 'react'
import {
  AudioLines,
  Check,
  ChevronDown,
  CircleCheck,
  CloudDownload,
  FileInput,
  LoaderCircle,
  Trash2,
  Unplug,
} from 'lucide-react'
import { call, describeError, type Snapshot } from './bridge'
import { Row, Sheet, Tick } from './ui'

export type Doc = { ref?: string; taskId?: string; name: string; size: number }
export type Profile = {
  baseUrl: string
  model: string
  kind: 'chat' | 'responses'
  hasKey: boolean
  speech: 'off' | 'api' | 'local'
  speechModel: string
  visionModel: string
  localReady?: boolean
}
type Draft = Profile & { apiKey: string; clearKey: boolean }
export const initialProfile: Profile = {
  baseUrl: '',
  model: '',
  kind: 'chat',
  hasKey: false,
  speech: 'off',
  speechModel: 'whisper-1',
  visionModel: '',
}
export function Choice({
  label,
  value,
  labels,
  change,
  disabled = false,
}: {
  label: string
  value: string
  labels: Record<string, string>
  change: (v: string) => void
  disabled?: boolean
}) {
  return (
    <label className="input-label">
      {label}
      <span className="picker">
        <select disabled={disabled} value={value} onChange={(e) => change(e.target.value)} aria-label={label}>
          {Object.entries(labels).map(([v, text]) => (
            <option key={v} value={v}>
              {text}
            </option>
          ))}
        </select>
        <ChevronDown />
      </span>
    </label>
  )
}
export function Input({
  label,
  value,
  onChange,
  placeholder = '',
  secret = false,
  max = 256,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  placeholder?: string
  secret?: boolean
  max?: number
}) {
  return (
    <label className="input-label">
      {label}
      <input
        type={secret ? 'password' : 'text'}
        value={value}
        autoComplete="off"
        autoCorrect="off"
        spellCheck={false}
        autoCapitalize="off"
        placeholder={placeholder}
        maxLength={max}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  )
}

export function AISettings({
  close,
  profile,
  state,
  update,
  refresh,
  toast,
}: {
  close: () => void
  profile: Profile
  state: Snapshot
  update: (v: Profile) => void
  refresh: () => Promise<void>
  toast: (s: string) => void
}) {
  const [draft, set] = useState<Draft>({ ...profile, apiKey: '', clearKey: false })
  const [loading, wait] = useState('')
  const [list, models] = useState<string[]>([])
  const [feedback, say] = useState('')
  const [err, fail] = useState('')
  const [confirm, ask] = useState<'' | 'clear' | 'remove' | 'install'>('')
  const same = draft.baseUrl.trim() === profile.baseUrl
  const modelTask = state.items.find(
    (t) => t.kind === 'model' && ['queued', 'running', 'paused', 'failed'].includes(t.status),
  )
  const ready = !!state.localReady
  const patch = (fields: Partial<Draft>) => {
    set((d) => ({ ...d, ...fields }))
    say('')
    fail('')
  }
  async function run(action: string) {
    if (loading) return
    wait(action)
    fail('')
    say('')
    try {
      if (action === 'ai.models') {
        const data = await call<string[]>(action, draft)
        models(data)
        if (!data.length) say('服务未返回列表，请手动填写模型名称。')
      } else if (action === 'ai.test') say(await call<string>(action, draft))
      else if (action === 'ai.clear' || action === 'ai.save') {
        const value = await call<Profile>(action, action === 'ai.clear' ? {} : draft)
        update(value)
        toast(action === 'ai.save' ? '手机 AI 设置已保存' : '已移除手机连接信息')
        close()
      } else if (action === 'speech.remove') {
        await call(action)
        await refresh()
        say('已移除转写模型')
      } else {
        const sources = action === 'pick.model' ? await call<Doc[] | null>('pick.model') : undefined
        if (sources === null) return
        await call('create', { kind: 'model', sources })
        await refresh()
        say('已加入组件队列，可在 AI 总结页查看进度。')
      }
    } catch (e) {
      fail(describeError(e))
    } finally {
      wait('')
      ask('')
    }
  }
  const pending = (a: string) => (loading === a ? <LoaderCircle className="spin" /> : null)
  return (
    <Sheet
      title="手机 AI 设置"
      close={close}
      foot={
        <>
          {err && (
            <p className="err" role="alert">
              {err}
            </p>
          )}
          {feedback && <p className="hint result-text">{feedback}</p>}
          {confirm ? (
            <div className="inline-confirm">
              <p>
                {confirm === 'install'
                  ? '将从 Hugging Face 下载约 190 MB 的 Whisper 模型，建议使用 Wi-Fi。'
                  : confirm === 'clear'
                    ? '清除手机保存的 AI 地址、模型和密钥？已生成的笔记会保留。'
                    : '从手机移除本机转写模型？'}
              </p>
              <div className="buttons">
                <button className="secondary" onClick={() => ask('')}>
                  取消
                </button>
                <button
                  className={'primary' + (confirm === 'install' ? '' : ' red')}
                  disabled={!!loading}
                  onClick={() =>
                    run(
                      confirm === 'install' ? 'install' : confirm === 'clear' ? 'ai.clear' : 'speech.remove',
                    )
                  }
                >
                  {confirm === 'install' ? '下载模型' : '确认移除'}
                </button>
              </div>
            </div>
          ) : (
            <button disabled={!!loading} className="primary" onClick={() => run('ai.save')}>
              {pending('ai.save') || <Check />}保存设置
            </button>
          )}
        </>
      }
    >
      <div className="stack">
        <Choice
          label="接口类型"
          value={draft.kind}
          labels={{ chat: 'Chat Completions', responses: 'Responses' }}
          change={(v) => patch({ kind: v as Draft['kind'] })}
        />
        <Input
          label="API 基础地址"
          value={draft.baseUrl}
          placeholder="https://api.openai.com/v1"
          max={2048}
          onChange={(v) => {
            models([])
            patch({ baseUrl: v })
          }}
        />
        <Input
          label="API 密钥"
          secret
          max={8192}
          value={draft.apiKey}
          placeholder={profile.hasKey && same ? '已保存，留空保留' : '输入当前服务的密钥'}
          onChange={(apiKey) => patch({ apiKey })}
        />
        {profile.hasKey && !same && <p className="hint">服务地址已变更，原来的密钥不会发送到新地址。</p>}
        <Input
          label="文字模型"
          value={draft.model}
          placeholder="手动输入或从列表选择"
          onChange={(model) => patch({ model })}
        />
        <div className="tools">
          <button className="link" disabled={!!loading} onClick={() => run('ai.models')}>
            {pending('ai.models')}获取模型列表
          </button>
          <button className="link" disabled={!!loading} onClick={() => run('ai.test')}>
            {pending('ai.test')}测试文字连接
          </button>
        </div>
        {list.length > 0 && (
          <Choice
            label="可用模型"
            value={list.includes(draft.model) ? draft.model : ''}
            labels={{ '': '选择文字模型', ...Object.fromEntries(list.map((v) => [v, v])) }}
            change={(model) => patch({ model })}
          />
        )}
        <p className="hint">
          仅本机回环地址支持 HTTP。测试会发送简短文字，可能消耗少量额度。密钥由 Android Keystore 加密保护。
        </p>
        <h3 className="subheading">
          <AudioLines />
          语音与画面
        </h3>
        <Choice
          label="无字幕时的语音服务"
          value={draft.speech}
          labels={{
            off: '不转写，仅使用可用字幕',
            local: 'Whisper · 本机转写',
            api: '在线转写 · 使用同一接口',
          }}
          change={(s) => patch({ speech: s as Draft['speech'] })}
        />
        {draft.speech === 'api' && (
          <Input
            label="语音模型"
            value={draft.speechModel}
            placeholder="whisper-1"
            onChange={(speechModel) => patch({ speechModel })}
          />
        )}
        {(draft.speech === 'local' || ready) && (
          <div className="model-box">
            <b>Whisper small · 多语言</b>
            {ready ? (
              <>
                <p className="success">
                  <CircleCheck />
                  已安装，转写时音频留在手机。
                </p>
                <button className="link danger" onClick={() => ask('remove')}>
                  <Trash2 />
                  移除模型
                </button>
              </>
            ) : (
              <>
                <p className="hint">转写会使用手机 CPU。可导入 ggml-small-q5_1.bin 或电脑端的离线组件包。</p>
                {modelTask && (
                  <p className={modelTask.error ? 'err' : 'hint'}>
                    {modelTask.error || modelTask.stage + ' · ' + Math.floor(modelTask.progress) + '%'}
                  </p>
                )}
                <div className="tools">
                  <button className="link" disabled={!!loading} onClick={() => ask('install')}>
                    <CloudDownload />
                    按需下载
                  </button>
                  <button className="link" disabled={!!loading} onClick={() => run('pick.model')}>
                    <FileInput />
                    导入模型
                  </button>
                </div>
              </>
            )}
          </div>
        )}
        <Input
          label="视觉模型（可选）"
          value={draft.visionModel}
          placeholder="留空使用文字模型，需支持图片"
          onChange={(visionModel) => patch({ visionModel })}
        />
        {(profile.model || profile.hasKey) && (
          <Row title="清除手机 AI 设置" icon={Unplug} danger onClick={() => ask('clear')} />
        )}
      </div>
    </Sheet>
  )
}

export function CheckOption({
  label,
  checked,
  toggle,
}: {
  label: string
  checked: boolean
  toggle: () => void
}) {
  return (
    <button className="check-option" aria-pressed={checked} onClick={toggle}>
      <Tick on={checked} />
      {label}
    </button>
  )
}
