/** Text for searching: "İSTANBUL", "istanbul" and "Istanbul" all match. */
export const fold = (value: string) =>
  value
    .toLocaleLowerCase('tr-TR')
    .replaceAll('ı', 'i')
    .normalize('NFKD')
    .replace(/\p{Mark}/gu, '')
