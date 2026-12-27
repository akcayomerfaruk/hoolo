# Interface and desktop shell

- `src/core/`: connection, state, address, theme and shortcuts
- `src/features/`: one folder per page; `store.ts` holds the data, the `.tsx` files the view
- `src/ui/`: shared buttons, fields, dialogs and notifications
- `src/i18n/`: Turkish and English texts; a test checks that both have the same keys
- `src/styles/`: themes and layout
- `electron/`: window, tray, shortcuts and the Python service
- `tests/`: tests that open the real app

Running and packaging: [Development](../docs/development.md) · Tests: [Testing](../docs/testing.md)
