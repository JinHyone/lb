import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Download, X } from 'lucide-react'
import { type Message, dateTime, request } from './api'
import { ErrorState, Loading } from './ui'

const types: Record<string,string> = { text:'텍스트', image:'이미지', video:'동영상', audio:'음성', sticker:'스티커', location:'위치', file:'파일' }
export function localDay(value: string | Date, zone='Asia/Seoul') {
  const d = typeof value==='string' ? new Date(value) : value
  if (Number.isNaN(d.getTime())) return ''
  return new Intl.DateTimeFormat('sv-SE',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).format(d)
}
export function dayLabel(value:string) {
  const d=new Date(value+'T12:00:00Z')
  return Number.isNaN(d.getTime())?value:d.toLocaleDateString('ko-KR',{timeZone:'UTC',year:'numeric',month:'long',day:'numeric',weekday:'short'})
}
export function clock(value:string,zone:string) {
  const d=new Date(value)
  return Number.isNaN(d.getTime())?value:d.toLocaleTimeString('ko-KR',{timeZone:zone,hour:'2-digit',minute:'2-digit'})
}
export function Highlight({text, term}:{text:string;term:string}) {
  if (!term) return <>{text}</>
  const at=text.toLocaleLowerCase().indexOf(term.toLocaleLowerCase())
  if(at<0)return <>{text}</>
  return <>{text.slice(0,at)}<mark>{text.slice(at,at+term.length)}</mark>{text.slice(at+term.length)}</>
}
export function MediaViewer({items, index, move, close}:{items:Message[];index:number;move:(n:number)=>void;close:()=>void}) {
  const dialog=useRef<HTMLDialogElement>(null)
  const item=items[index]
  const [url,setUrl]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  const [extension,setExtension]=useState(''),[download,setDownload]=useState('')
  useEffect(()=>{
    const el=dialog.current
    el?.showModal()
    return ()=>{if(el?.open)el.close()}
  },[])
  useEffect(()=>{
    if(!item)return
    const controller=new AbortController()
    let objectUrl=''
    setUrl('');setDownload('');setError('');setBusy(true)
    request<Blob|{url:string;type:string;download:string}>('/api/dashboard/message-media/'+encodeURIComponent(item.id)+'?direct=true',{signal:controller.signal})
      .then(blob=>{if(!controller.signal.aborted){if(blob instanceof Blob){objectUrl=URL.createObjectURL(blob);setUrl(objectUrl)}
        else {setUrl(blob.url);setDownload(blob.download)}
        setExtension(({'image/jpeg':'jpg','image/png':'png','image/gif':'gif','image/webp':'webp','image/bmp':'bmp','image/tiff':'tiff','image/avif':'avif','image/heic':'heic','image/heif':'heif','video/mp4':'mp4','audio/mp4':'m4a','audio/x-m4a':'m4a','audio/mpeg':'mp3','audio/wav':'wav','audio/ogg':'ogg','audio/flac':'flac','audio/aac':'aac'} as Record<string,string>)[blob.type]||'bin')}})
      .catch(e=>{if(!controller.signal.aborted)setError(e.message)})
      .finally(()=>{if(!controller.signal.aborted)setBusy(false)})
    return ()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl)}
  },[item?.id])
  if(!item)return null
  return <dialog ref={dialog} className="media-dialog" onClose={close} onClick={e=>{if(e.target===e.currentTarget)close()}}
    onKeyDown={e=>{if(['AUDIO','VIDEO','INPUT'].includes((e.target as HTMLElement).tagName))return; if(e.key==='ArrowLeft'&&index>0){e.preventDefault();move(index-1)}
      if(e.key==='ArrowRight'&&index<items.length-1){e.preventDefault();move(index+1)}}}>
    <header><div><strong>{types[item.message_type]}</strong><small>{dateTime(item.created_at)}</small></div>
      <button onClick={close} aria-label="미디어 닫기"><X size={19}/></button></header>
    <div className="media-stage">
      {busy?<Loading/>:error?<ErrorState message={error}/>:url ? item.message_type==='video'
        ? <video controls playsInline preload="metadata" src={url} onError={()=>setError("재생할 수 없습니다. 다시 열어 주세요.")}/> : item.message_type==='audio'
        ? <audio controls preload="metadata" onError={()=>setError("재생할 수 없습니다. 다시 열어 주세요.")} src={url} aria-label="채팅 음성 재생"/> : <img referrerPolicy="no-referrer" src={url} onError={()=>setError("이미지를 불러올 수 없습니다.")} alt="채팅 이미지"/> : null}
    </div>
    <footer><button disabled={index===0} onClick={()=>move(index-1)} aria-label="이전 미디어"><ChevronLeft size={17}/></button>
      <span>{index+1} / {items.length}</span><button disabled={index===items.length-1} onClick={()=>move(index+1)} aria-label="다음 미디어"><ChevronRight size={17}/></button>
      {url&&<a className="media-download" href={download||url} target="_blank" rel="noreferrer" download={'line-'+item.id+'.'+extension}><Download size={16}/> 다운로드</a>}</footer>
  </dialog>
}
