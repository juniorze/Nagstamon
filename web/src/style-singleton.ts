import { useEffect } from 'react'

/*
 * Replaces the package of the same name, see vite.config.ts. Dialogs and menus use it to stop scrolling behind them.
 * The original writes a <style> element, which the content security policy of DashManage refuses.
 */
export function styleSingleton() {
  return function Sheet({ styles }: { styles: string, dynamic?: boolean }) {
    useEffect(() => {
      const sheet = new CSSStyleSheet()
      sheet.replaceSync(styles)
      document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet]
      return () => {
        document.adoptedStyleSheets = document.adoptedStyleSheets.filter(other => other !== sheet)
      }
    }, [styles])
    return null
  }
}
