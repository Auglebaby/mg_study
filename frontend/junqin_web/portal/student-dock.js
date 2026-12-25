import { renderButler } from './butler.js'

// The overlay and the full-page student butler share the same in-memory conversation.
export function installStudentChat({root, signal, token, conversation, expire, pages, companion, openEventSignup}) {
  const panel=document.createElement('dialog')
  panel.className='bt-float'
  panel.setAttribute('aria-label','AI 留学管家')
  root.append(panel)
  const compact = matchMedia('(max-width: 900px)')
  compact.addEventListener('change',()=>{
    if (compact.matches && panel.open) location.hash='#student/butler'
  },{signal})
  let mounted=false
  function open() {
    if(compact.matches) {
      location.hash='#student/butler'
      return
    }
    if(!panel.open) panel.showModal()
    if (!mounted) {
      renderButler({root:panel, token, pages, expire, floating:true, signal, conversation, openEventSignup,
        back:()=>panel.close()})
      mounted=true
    }
    panel.querySelector('.bt-box textarea')?.focus({preventScroll:true})
  }
  panel.addEventListener('click',event=>{
    if(event.target===panel || event.target.closest('a[href^="#student/"]'))panel.close()
  })
  signal.addEventListener('abort',()=>{panel.close();panel.remove()},{once:true})
  companion.bindStudentChat(open,signal)
}
