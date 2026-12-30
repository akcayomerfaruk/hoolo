import { Onboarding, PAGE_VIEWS } from '../pages'
import { MainWindow, SmallWindow } from '../windows'

/** Windows and pages load when they are shown. A test has them ready, so it never waits for a file. */
export const loadWindows = () =>
  Promise.all(
    [MainWindow, SmallWindow, Onboarding, ...Object.values(PAGE_VIEWS)].map((part) =>
      part.preload(),
    ),
  )
