import { useState } from 'react'
import { call, chooseCli } from './api'
import {
  entries,
  languages,
  localSpeech,
  modes,
  styles,
  modelChoices,
  type Draft,
  type AIProps,
  type Options,
  type Prefs,
  type Profile,
} from './ai'
import { message } from './model'
import { Checkbox, Dialog, GlyphButton, Icon, Select, Switch } from './control'

const kinds = { chat: 'Chat Completions', responses: 'Responses API', codex: 'Codex CLI' }
function blank(profile?: Profile): Draft {
  return {
    name: '',
    kind: 'chat',
    baseUrl: 'https://api.openai.com/v1',
    cliPath: '',
    model: '',
    id: '',
    hasKey: false,
    ...profile,
    apiKey: '',
    clearKey: false,
  }
}

export function NoteOptions({
  options,
  update,
  profiles,
}: {
  options: Options
  update: (patch: Partial<Options>) => void
  profiles?: Profile[]
}) {
  return (
    <>
      <div className="field-pair">
        <Select
          label="笔记类型"
          value={options.style}
          options={entries(styles)}
          change={(style) => update({ style })}
        />
        <Select
          label="输出语言"
          value={options.language}
          options={entries(languages)}
          change={(language) => update({ language })}
        />
      </div>
      <div className={profiles ? 'field-pair' : ''}>
        <Select
          label="分析方式"
          value={options.mode}
          options={entries(modes)}
          change={(mode) =>
            update({
              mode,
              vision: mode === 'visual' ? true : options.mode === 'visual' ? false : options.vision,
            })
          }
        />
        {profiles && (
          <Select
            label="总结服务"
            value={options.profile}
            options={
              profiles.length
                ? profiles.map((p) => ({ value: p.id, label: p.name }))
                : [{ value: '', label: '请先连接服务' }]
            }
            disabled={!profiles.length}
            change={(profile) => update({ profile })}
          />
        )}
      </div>
    </>
  )
}

function Field({
  label,
  value,
  placeholder,
  change,
  password = false,
  disabled = false,
  children,
}: {
  label: string
  value: string
  placeholder?: string
  change: (v: string) => void
  password?: boolean
  disabled?: boolean
  children?: React.ReactNode
}) {
  return (
    <div className="ai-field">
      <label>
        <span className="label">{label}</span>
        <input
          type={password ? 'password' : 'text'}
          autoComplete="off"
          spellCheck={false}
          placeholder={placeholder}
          value={value}
          onChange={(e) => change(e.target.value)}
          disabled={disabled}
          maxLength={password ? 7000 : 2048}
        />
      </label>
      {children}
    </div>
  )
}

export function AISettings({
  ai,
  close,
  refresh,
  toast,
}: { close: () => void } & Pick<AIProps, 'ai' | 'toast' | 'refresh'>) {
  const [tab, setTab] = useState<'connection' | 'roles' | 'choices'>('connection')
  const [draft, setDraft] = useState<Draft>(() =>
    blank(ai.profiles.find((p) => p.id === ai.settings.profile) ?? ai.profiles[0]),
  )
  const [prefs, setPrefs] = useState(ai.settings)
  const [models, setModels] = useState<string[]>([])
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [confirm, setConfirm] = useState(false)
  const cli = draft.kind === 'codex'
  const config = tab !== 'connection'
  const onDevice = prefs.speechProfile === localSpeech
  const edit = (p: Partial<Draft>) => {
    setDraft((d) => ({ ...d, ...p }))
    setError('')
    setInfo('')
    setConfirm(false)
    if ('kind' in p || 'baseUrl' in p || 'apiKey' in p || 'id' in p) setModels([])
  }
  const patch = (p: Partial<Prefs>) => {
    setPrefs((d) => ({ ...d, ...p }))
    setError('')
    setInfo('')
  }
  const reset = (target: 'connection' | 'roles' | 'choices') => {
    setTab(target)
    setError('')
    setInfo('')
    setConfirm(false)
  }
  const run = async (type: string, work: () => Promise<void>) => {
    if (busy) return
    setBusy(type)
    setInfo('')
    setError('')
    try {
      await work()
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy('')
    }
  }
  const choose = () =>
    run('cli', async () => {
      const cliPath = await chooseCli()
      if (cliPath) edit({ cliPath })
    })
  const list = () =>
    run('list', async () => {
      const rows = await call<string[]>('ai.models', { profile: draft })
      setModels(rows)
      if (!rows.length) setInfo('没有读到模型列表，可直接填写名称。')
    })
  const test = (purpose: 'text' | 'vision' | 'speech' = 'text', testAudio = false) =>
    run('test', async () => {
      const profile =
        purpose === 'text'
          ? draft
          : ai.profiles.find(
              (p) => p.id === (purpose === 'speech' ? prefs.speechProfile : prefs.visionProfile),
            )
      if (!profile) throw Error('请先选择对应的服务。')
      const model =
        (purpose === 'speech' ? prefs.speechModel : purpose === 'vision' ? prefs.visionModel : '') ||
        profile.model
      setInfo(
        await call<string>('ai.test', {
          profile: { ...profile, model },
          purpose,
          ...(testAudio ? { testAudio: true } : {}),
        }),
      )
    })
  const save = () =>
    run('save', async () => {
      if (config) {
        await call('ai.configure', prefs)
        await refresh()
        close()
        toast(tab === 'roles' ? '已保存模型分配' : '已保存总结偏好')
      } else {
        const p = await call<Profile>('ai.saveProfile', { profile: draft })
        await refresh()
        edit(blank(p))
        if (!prefs.profile) patch({ profile: p.id })
        setInfo('已保存。请在“模型分配”里选择总结、语音和画面服务。')
      }
    })
  const remove = () =>
    run('remove', async () => {
      await call('ai.deleteProfile', { id: draft.id })
      const remaining = ai.profiles.filter((p) => p.id !== draft.id)
      const next = { ...ai.settings }
      for (const role of ['profile', 'speechProfile', 'visionProfile'] as const) {
        if (next[role] === draft.id) {
          next[role] = ''
          next.auto = false
          if (role === 'visionProfile') next.vision = false
          if (role !== 'profile') next.mode = 'auto'
        }
      }
      if (!next.profile && remaining.length) next.profile = remaining[0].id
      await refresh()
      setPrefs(next)
      edit(blank(remaining[0]))
      setInfo('连接已删除，已有笔记会保留。')
    })
  const http = [
    { value: '', label: '不使用' },
    ...ai.profiles.filter((p) => p.kind !== 'codex').map((p) => ({ value: p.id, label: p.name })),
  ]
  const canSave = !!(config
    ? prefs.profile
    : draft.kind === 'codex' || (draft.model.trim() && draft.baseUrl.trim()))
  return (
    <Dialog title="AI 设置" close={close} large>
      <nav className="note-tabs" aria-label="AI 设置分栏">
        <button aria-current={!config || undefined} disabled={!!busy} onClick={() => reset('connection')}>
          服务连接
        </button>
        <button
          aria-current={tab === 'roles' || undefined}
          disabled={!!busy || !ai.profiles.length}
          onClick={() => reset('roles')}
        >
          模型分配
        </button>
        <button
          aria-current={tab === 'choices' || undefined}
          disabled={!!busy || !ai.profiles.length}
          onClick={() => reset('choices')}
        >
          总结偏好
        </button>
      </nav>
      <div className="settings-scroll ai-config" key={tab}>
        {!config ? (
          <fieldset className="ai-fields" disabled={!!busy}>
            {ai.profiles.length > 0 && (
              <div className="ai-row">
                <Select
                  label="已保存连接"
                  compact
                  value={draft.id}
                  options={[...modelChoices(ai), { value: '', label: '新建连接' }]}
                  change={(id) => edit(blank(ai.profiles.find((p) => p.id === id)))}
                />
                <button type="button" className="text-button" onClick={() => edit(blank())}>
                  <Icon name="plus" size={16} />
                  新建连接
                </button>
              </div>
            )}
            <div className="field-pair">
              <Field
                label="连接名称"
                value={draft.name}
                change={(name) => edit({ name })}
                placeholder="如 本机服务、常用中转"
              />
              <Select
                label="接口类型"
                value={draft.kind}
                options={entries(kinds)}
                change={(kind) =>
                  edit({
                    kind,
                    baseUrl:
                      kind === 'codex' && draft.baseUrl === 'https://api.openai.com/v1' ? '' : draft.baseUrl,
                    apiKey: '',
                    cliPath: '',
                    clearKey: false,
                  })
                }
              />
            </div>
            {cli && (
              <Field
                label="Codex CLI 路径"
                value={draft.cliPath}
                change={(cliPath) => edit({ cliPath })}
                placeholder="留空，自动查找本机 codex"
              >
                <GlyphButton icon="folder-open" title="选择 CLI 程序" onClick={choose} />
              </Field>
            )}
            <Field
              label={cli ? '中转地址（可选）' : '接口地址 · Base URL'}
              value={draft.baseUrl}
              placeholder={cli ? '留空使用 CLI 登录或官方密钥' : 'http://127.0.0.1:8317/v1'}
              change={(baseUrl) => edit({ baseUrl })}
            />
            <p className="ai-help">
              {cli
                ? '使用本机 Codex CLI 执行文字总结。自定义地址需支持 Responses。'
                : '可用本机 OpenAI 兼容接口或 HTTPS 中转，一般填到 /v1。'}
            </p>
            <Field
              label="API 密钥"
              password
              disabled={draft.clearKey}
              value={draft.apiKey}
              change={(apiKey) => edit({ apiKey })}
              placeholder={draft.hasKey ? '已加密保存，留空沿用原密钥' : '无需密钥时留空'}
            />
            {draft.hasKey && (
              <Checkbox checked={draft.clearKey} set={(clearKey) => edit({ clearKey, apiKey: '' })}>
                清除已保存的密钥
              </Checkbox>
            )}
            <div className="ai-row align-bottom">
              <Field
                label={cli ? '模型名称（可选）' : '模型名称'}
                value={draft.model}
                change={(model) => edit({ model })}
                placeholder={cli ? '留空使用 CLI 默认模型' : '填写服务商提供的模型 ID'}
              />
              {(!cli || draft.baseUrl) && (
                <button type="button" className="btn btn--secondary" disabled={!draft.baseUrl} onClick={list}>
                  {busy === 'list' ? '读取中…' : '获取模型'}
                </button>
              )}
            </div>
            {!!models.length && (
              <Select
                label="选择可用模型"
                value={models.includes(draft.model) ? draft.model : ''}
                options={[
                  { value: '', label: '选择模型（' + models.length + ' 个）' },
                  ...models.map((value) => ({ value, label: value })),
                ]}
                change={(model) => edit({ model })}
              />
            )}
            <p className="ai-help">
              {cli ? '检测仅检查本机 CLI 版本。' : '测试连接可能计费。'}密钥由当前 Windows 账户加密保存。
            </p>
            <div className="ai-row">
              <button className="text-button" type="button" onClick={() => test()} disabled={!canSave}>
                <Icon name="plug" size={16} />
                {busy === 'test' ? '正在测试…' : cli ? '检测 CLI' : '测试连接'}
              </button>
              {draft.id && (
                <button
                  type="button"
                  className="text-button danger"
                  onClick={() => (confirm ? remove() : setConfirm(true))}
                >
                  {confirm ? '确认删除此连接' : '删除连接'}
                </button>
              )}
            </div>
          </fieldset>
        ) : tab === 'roles' ? (
          <fieldset className="ai-fields" disabled={!!busy}>
            <Select
              label="默认总结与问答服务"
              value={prefs.profile}
              options={modelChoices(ai)}
              change={(profile) => patch({ profile })}
            />
            <div className="field-pair">
              <Select
                label="语音转写服务"
                value={prefs.speechProfile}
                options={
                  ai.localSpeechAvailable || onDevice
                    ? [{ value: localSpeech, label: '本机转写 · Whisper' }, ...http]
                    : http
                }
                change={(speechProfile) => patch({ speechProfile })}
              />
              <Field
                label="转写模型"
                value={onDevice ? 'Whisper Small · 多语言' : prefs.speechModel}
                placeholder="whisper-1"
                disabled={!prefs.speechProfile || onDevice}
                change={(speechModel) => patch({ speechModel })}
              />
            </div>
            <div className="ai-row">
              {onDevice ? (
                <p className="ai-help">
                  {ai.localSpeechAvailable
                    ? '首次使用会下载本机转写组件。音频留在电脑上，转写文字交给总结服务。'
                    : '请在设置的组件页安装 Whisper。'}
                </p>
              ) : prefs.speechProfile ? (
                <>
                  <p className="ai-help">检查模型只查列表。测试转写发送 2 秒静音，可能计费。</p>
                  <button type="button" className="text-button" onClick={() => test('speech')}>
                    检查模型
                  </button>
                  <button
                    type="button"
                    className="text-button blue-link"
                    onClick={() => test('speech', true)}
                  >
                    测试转写
                  </button>
                </>
              ) : (
                <p className="ai-help">未启用语音转写。无字幕的讲解视频需要选择转写服务。</p>
              )}
            </div>
            <div className="field-pair">
              <Select
                label="画面识别服务"
                value={prefs.visionProfile}
                options={http}
                change={(visionProfile) =>
                  patch({ visionProfile, ...(!visionProfile ? { vision: false } : {}) })
                }
              />
              <Field
                label="视觉模型"
                value={prefs.visionModel}
                placeholder="默认使用该连接的模型"
                disabled={!prefs.visionProfile}
                change={(visionModel) => patch({ visionModel })}
              />
            </div>
            <div className="ai-row">
              <p className="ai-help">测试会发送一张合成图片，可能计费。</p>
              {prefs.visionProfile && (
                <button className="text-button" onClick={() => test('vision')}>
                  测试视觉
                </button>
              )}
            </div>
            <p className="ai-help">文字和语音可使用不同服务。Codex CLI 用于文字总结和问答。</p>
          </fieldset>
        ) : (
          <fieldset className="ai-fields" disabled={!!busy}>
            <NoteOptions options={prefs} update={patch} />
            <p className="ai-help">
              {prefs.mode === 'auto'
                ? onDevice
                  ? '优先读取字幕。没有字幕时在电脑上转写，再将文字发给总结服务。'
                  : '优先读取字幕。没有可用字幕时，使用已分配的语音服务。'
                : prefs.mode === 'speech'
                  ? onDevice
                    ? '本机分段识别语音，转写文字交给总结服务。'
                    : '从音视频中分段提取音轨并发送给语音服务。'
                  : prefs.mode === 'visual'
                    ? '仅发送抽取的关键画面，适合没有讲解的演示视频。'
                    : '只读取外挂字幕或内嵌文字字幕，不上传音频。'}
            </p>
            <Checkbox
              checked={prefs.mode === 'visual' || prefs.vision}
              disabled={!prefs.visionProfile || prefs.mode === 'visual'}
              set={(vision) => patch({ vision })}
            >
              默认分析关键画面
            </Checkbox>
            {!prefs.visionProfile && (
              <p className="ai-help">如需分析画面，请先在“模型分配”选择画面识别服务。</p>
            )}
            <div className="setting-line auto-note">
              <div>
                <strong>下载后自动总结</strong>
                <p>仅对之后提交的音视频和字幕下载生效。会按偏好联网处理，可能产生费用。</p>
              </div>
              <Switch label="下载后自动总结" on={prefs.auto} set={(auto) => patch({ auto })} />
            </div>
          </fieldset>
        )}
      </div>
      {error && (
        <p className="error-line" role="alert">
          {error}
        </p>
      )}
      {info && (
        <p className="ai-help positive" role="status">
          {info}
        </p>
      )}
      <div className="dialog-foot">
        <button type="button" className="btn btn--secondary" onClick={close}>
          关闭设置
        </button>
        <button type="button" className="btn btn--primary" disabled={!canSave || !!busy} onClick={save}>
          {busy === 'save' ? '正在保存…' : tab === 'roles' ? '保存分配' : config ? '保存偏好' : '保存连接'}
        </button>
      </div>
    </Dialog>
  )
}
