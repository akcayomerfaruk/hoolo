import type { IconName } from '../../ui/Icon'

const KINDS: Array<[IconName, number[]]> = [
  ['sun', [113]],
  ['partly', [116]],
  ['cloud', [119, 122]],
  ['fog', [143, 248, 260]],
  ['storm', [200, 386, 389, 392, 395]],
  [
    'snow',
    [179, 182, 227, 230, 317, 320, 323, 326, 329, 332, 335, 338, 350, 362, 365, 368, 371, 374, 377],
  ],
]

/** The numbers of the weather service; everything that is not named here is some kind of rain. */
export const skyIcon = (code: number | null, night = false): IconName => {
  if (code === null) return 'cloud'
  const icon = KINDS.find(([, codes]) => codes.includes(code))?.[0] ?? 'rain'
  return icon === 'sun' && night ? 'moon' : icon
}
