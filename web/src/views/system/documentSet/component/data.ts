

import { getBaseURL } from '/@/utils/baseUrl';

/*      标书版式             */
export interface btnChild {
  key: number,
  title:string,
  subTitle:string,
  icon: string
}

export interface btnD {
  title: string,
  subTitle: string,
  flag: string,
  choose: btnChild[]
}
export interface Params {
  id?: number,
  bid_table:number,
  bid_flow: number,
  img: string,
  bid_name: string,
  write_words : number,
  fontNum: number,
  bid_layout: number,
  bid_cover: number,
  bid_type: number,
  bid_kind: number,
  knowledges_name_company: any[],
  knowledges_name_person: any[],
  company_name: any,
  picture_id: any[],
  file_list: any
}
export interface fm {
    key: number,
    name: string,
    img: string,
    ischeck: boolean
}
export interface stpeOneOption {
  params: Params,
  fmLists: fm[],
  btnList: btnD[],
  bsbsList:any[]
}




/**
 * processImages — HTML 化后的图片 URL 改写函数。
 * 替代原 md 图片处理：正文已全面 HTML 化(P1),不再有 md ![](url) 语法,
 * 仅需处理 HTML <img src="..."> 的相对路径 → 拼接 base。
 * 注:mermaid 不再在此处做 DOM 处理(已无 vditor DOM 可操作);改由 tiptap MermaidCodeBlock 扩展承担。
 */
export const processImages = (html: string): string => {
  if (!html) return html;
  const base = getBaseURL().replace(/\/+$/, ''); // 去掉末尾斜杠

  // 处理 HTML <img src="..."> 标签：相对路径拼接 base
  html = html.replace(/<img([^>]+)src=(['"])(?!https?:\/\/)([^'"]+)\2([^>]*)>/gi, (match, before, q, src, after) => {
    let s = src.trim();
    if (/^data:/.test(s) || /^https?:\/\//i.test(s)) {
      return match;
    }
    if (s.startsWith('/')) {
      s = `${base}${s}`;
    } else {
      // 相对路径，确保 base + '/' + s
      s = `${base}/${s.replace(/^\.\/+|^\.\.\//, '')}`;
    }
    return `<img${before}src=${q}${s}${q}${after}>`;
  });

  return html;
};

