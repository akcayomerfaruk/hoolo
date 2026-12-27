import { describe, expect, it } from 'vitest'

import { base64ToBytes, bytesToBase64, floatToPcm16, resample } from './audio'
import { voiceCommand } from './conversation'

describe('spoken commands', () => {
  it('ends or mutes the conversation in both languages', () => {
    for (const spoken of [
      'Konuşmayı bitir.',
      'Tamam, canlı konuşmayı kapat',
      'Please end the conversation',
    ])
      expect(voiceCommand(spoken)).toBe('end')
    for (const spoken of ['Sus.', 'Mikrofonu kapat', 'Stop listening'])
      expect(voiceCommand(spoken)).toBe('mute')
  })

  it('leaves ordinary sentences alone', () => {
    for (const spoken of [
      'Susam alır mısın?',
      'Konuşma metnini bitirelim',
      'Bana sessiz bir yer öner',
      '',
    ])
      expect(voiceCommand(spoken)).toBeNull()
  })
})

describe('sound', () => {
  it('survives the way to text and back', () => {
    const bytes = Uint8Array.from({ length: 70_000 }, (_, index) => index % 256)
    expect(base64ToBytes(bytesToBase64(bytes))).toEqual(bytes)
  })

  it('keeps loud samples inside the range', () => {
    const view = new DataView(floatToPcm16(Float32Array.from([-2, 0, 2])).buffer)
    expect([0, 2, 4].map((offset) => view.getInt16(offset, true))).toEqual([-32768, 0, 32767])
  })

  it('changes the rate without changing the level', () => {
    const slower = resample(new Float32Array(480).fill(0.5), 48_000, 16_000)
    expect(slower).toHaveLength(160)
    expect(slower.every((sample) => sample === 0.5)).toBe(true)
  })
})
