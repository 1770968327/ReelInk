import { describe, expect, it } from 'vitest'
import {
  choices,
  clipKey,
  defaults,
  duration,
  matchTasks,
  size,
  useFormats,
  type Clip,
  type Task,
} from './model'

const clip: Clip = {
  platform: 'x',
  url: 'https://x.com/i/status/10000',
  title: '慢镜头',
  duration: 43,
  author: 'Alice',
  thumbnail: '',
}
describe('metadata and task settings', () => {
  it('uses a stable key including the video index for multi-video posts', () => {
    expect(clipKey({ ...clip, index: 2 })).not.toBe(clipKey({ ...clip, index: 1 }))
    expect(clipKey({ ...clip, title: 'changed' })).toBe(clipKey(clip))
  })
  it('uses only the common output formats for local input', () => {
    const video: Clip = { ...clip, platform: 'local', availableFormats: ['mp4', 'mp3', 'cover'] }
    const audio: Clip = { ...clip, platform: 'local', availableFormats: ['mp3'] }
    const subtitle: Clip = { ...clip, platform: 'local', availableFormats: ['srt'] }
    expect(useFormats([audio, video], true)).toEqual(['mp3'])
    expect(useFormats([subtitle, video], true)).toEqual([])
    expect(useFormats([clip], false)).toEqual(['mp4', 'mp3', 'cover', 'srt'])
  })
  it('isolates online options, local files and the optional subtitle translator', () => {
    const translated = { language: 'en', model: 'test', bilingual: true }
    const settings = { ...defaults, cover: true, subtitles: true, quality: '720' }
    expect(choices(clip, settings, translated)).toMatchObject({
      quality: '720',
      cover: true,
      subtitles: true,
    })
    expect(choices(clip, settings, translated)).not.toHaveProperty('translation')
    const local = { ...clip, platform: 'local' as const }
    expect(choices(local, settings)).toMatchObject({ quality: 'best', cover: false, subtitles: false })
    expect(choices(local, { ...settings, format: 'srt' }, translated)).toMatchObject({
      translation: translated,
    })
    expect(choices(clip, { ...settings, format: 'mp3' })).toMatchObject({
      quality: 'best',
      cover: true,
      subtitles: true,
    })
  })
  it('searches history by author, title, path, site and final status', () => {
    const row = { ...clip, status: 'completed', path: '目录/结果.mp4' } as Task
    for (const term of [' alice ', '慢镜', '结果', 'X'])
      expect(matchTasks([row], term, 'all', 'all')).toHaveLength(1)
    expect(matchTasks([row], '', 'youtube', 'all')).toHaveLength(0)
    expect(matchTasks([row], '', 'x', 'cancelled')).toHaveLength(0)
  })
  it('shows readable sizes and long times', () => {
    expect(size(1_048_576)).toBe('1.0 MB')
    expect(size(Infinity)).toBe('0 B')
    expect(duration(3663)).toBe('1:01:03')
    expect(duration(9)).toBe('00:09')
    expect(duration(-5)).toBe('')
  })
})
