import { Check, Plus, Minus } from 'lucide-react'
import { Select } from './control'
import { themes, chineseFonts, westernFonts, smallest, largest, type Appearance } from './typography'

type Props = { value: Appearance; change: (patch: Partial<Appearance>) => void; disabled: boolean }

export function AppearancePanel({ value, change, disabled }: Props) {
  const size = value.size
  return (
    <div className="appearance-panel settings-scroll">
      <fieldset className="appearance-block">
        <legend className="label">主题</legend>
        <div className="theme-options">
          {themes.map((theme) => (
            <button
              type="button"
              key={theme.value}
              aria-pressed={theme.value === value.theme}
              disabled={disabled}
              className="theme-choice"
              onClick={() => change({ theme: theme.value })}
            >
              <span className="theme-swatch" data-palette={theme.value} aria-hidden="true">
                <span className="fake-rail">
                  <i />
                  <i />
                  <i />
                </span>
                <span className="fake-body">
                  <i />
                  <i />
                  <i />
                </span>
              </span>
              <span className="theme-name">
                {theme.label}
                <span className="theme-tick">
                  {theme.value === value.theme && <Check aria-hidden="true" size={12} strokeWidth={3} />}
                </span>
              </span>
            </button>
          ))}
        </div>
      </fieldset>
      <div className="field-pair">
        <Select
          label="中文字体"
          options={[...chineseFonts]}
          value={value.typeface}
          change={(typeface) => change({ typeface })}
          disabled={disabled}
        />
        <Select
          label="英文字体"
          options={[...westernFonts]}
          value={value.latin}
          change={(latin) => change({ latin })}
          disabled={disabled}
        />
      </div>
      <div className="appearance-block">
        <div className="size-label">
          <label htmlFor="font-size-control" className="label">
            界面字号
          </label>
          <output htmlFor="font-size-control">{size} px</output>
        </div>
        <div className="size-stepper">
          <button
            type="button"
            aria-label="减小字号"
            disabled={disabled || size <= smallest}
            onClick={() => change({ size: size - 1 })}
          >
            <Minus size={17} aria-hidden="true" />
          </button>
          <input
            type="range"
            id="font-size-control"
            disabled={disabled}
            min={smallest}
            max={largest}
            step="1"
            value={size}
            aria-valuetext={size + ' 像素'}
            onChange={(event) => change({ size: Number(event.target.value) })}
          />
          <button
            type="button"
            aria-label="增大字号"
            disabled={disabled || size >= largest}
            onClick={() => change({ size: size + 1 })}
          >
            <Plus size={17} aria-hidden="true" />
          </button>
        </div>
      </div>
      <div className="type-preview" aria-label="字体预览">
        <h3>影像手记 · 山间日出</h3>
        <div>LiteSave Studio　MP4　1080p　03:25</div>
        <p>第一束光越过山脊，湖面的薄雾渐渐散开。</p>
      </div>
      <p className="appearance-hint">改动会实时预览。保存后，下次打开将沿用这套外观。</p>
    </div>
  )
}
