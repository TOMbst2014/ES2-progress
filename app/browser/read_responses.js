// Read only visible response containers, never the whole page or the user's input.
() => {
 const assistant='[data-message-author-role="assistant"],[data-message-role="assistant"],[data-role="assistant"],[data-testid="assistant-message"],[data-testid="receive_message"],[data-testid="received_message"],[data-testid="message-receive"],article[aria-label*="assistant" i]';
 const selectors=[assistant,'[data-testid="message_text_content"]','.ds-markdown','.markdown-body','[class*="markdown"]'];
 let nodes=[...new Set(selectors.flatMap(s=>[...document.querySelectorAll(s)]))];
 nodes=nodes.filter(e=>e.getBoundingClientRect().height && getComputedStyle(e).visibility==='visible'
   && !e.closest('textarea,[contenteditable="true"],[role="textbox"],[data-role="user"],[data-message-role="user"],[data-message-author-role="user"],[data-testid="send_message"],[data-testid="sent_message"]'));
 // Avoid returning nested fragments as independent model responses.
 nodes=nodes.filter(e=>!nodes.some(parent=>parent!==e&&parent.contains(e)));
 if(!window.__verityResponseIds)window.__verityResponseIds={map:new WeakMap(),next:0};
 const ids=window.__verityResponseIds;
 return nodes.slice(-20).map(e=>{
   if(!ids.map.has(e))ids.map.set(e,++ids.next);
   return {id:ids.map.get(e),assistant:!!e.closest(assistant),text:e.innerText||'',links:[...e.querySelectorAll('a[href]')].map(a=>({url:a.href,title:a.innerText||a.title||a.href}))};
 });
}
