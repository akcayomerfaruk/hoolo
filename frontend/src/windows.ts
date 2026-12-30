import { onDemand } from './ui/onDemand'

// Every window loads only what it shows.
export const MainWindow = onDemand(() => import('./MainWindow').then((file) => file.MainWindow))
export const SmallWindow = onDemand(() => import('./SmallWindow').then((file) => file.SmallWindow))
