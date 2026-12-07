import { useRouter } from 'vue-router'
import pic1 from '/@/assets/img/documentSet/style-pic-default.png'
import pic2 from '/@/assets/img/documentSet/style-pic-tech.png'
import fm1 from '/@/assets/img/documentSet/bsbj1.jpg'
import fm2 from '/@/assets/img/documentSet/bsbj2.jpg'
import fm3 from '/@/assets/img/documentSet/bsbj3.jpg'
import icon1 from '/@/assets/img/documentSet/ic_writing_table_cnt_none.png'
import icon2 from '/@/assets/img/documentSet/ic_writing_table_cnt_few.png'
import icon3 from '/@/assets/img/documentSet/ic_writing_table_cnt_many.png'
import icon7 from '/@/assets/img/documentSet/no-pic-icon.png'
import icon8 from '/@/assets/img/documentSet/auto-pic-icon.png'

import { stpeOneOption } from './data'
import { estimateWordCount } from '/@/utils/wordCount'
export default class createCrudOptions {
    stpeOneOption: stpeOneOption
    constructor(){
        this.stpeOneOption = {
            params: {
                file_list: '',
                bid_name: '',
                write_words : 40,
                bid_table: 1,
                bid_flow: 1,
                img: '少量图片',
                fontNum: 2.6,
                bid_layout: 0,
                bid_cover: 2,
                bid_type: 0,
                bid_kind: 0,
                knowledges_name_company: [],
                knowledges_name_person: [],
                company_name: null,
                picture_id: [],
            },
            fmLists:[
                {
                    key: 1,
                    name: '封面1',
                    img: fm1,
                    ischeck: false
                },
                {
                    key: 2,
                    name: '封面2',
                    img: fm2,
                    ischeck: true
                },
                {
                    key: 3,
                    name: '封面3',
                    img: fm3,
                    ischeck: false
                }
            ],
            bsbsList:[
                {
                    key: 0,
                    name:'常规文字',
                    img: pic1,
                    isCustomize: false,
                    ischeck: true,
                },
                {
                    key: 1,
                    name:'图文并茂',
                    img: pic2,
                    isCustomize: false,
                    ischeck: false,
                },
            ],
            btnList: [
                { 
                    title:'表格',
                    subTitle: '平均三页一个表格',
                    flag: 'bid_table',
                    choose:[
                    {
                        key: 0,
                        title: '无表格',
                        subTitle:'',
                        icon:icon1
                    },
                    {
                        key: 1,
                        title: '适量表格',
                        subTitle:'平均三页一个表格',
                        icon:icon2
                    },
                    {
                        key: 2,
                        title: '大量表格',
                        subTitle:'平均一页一个表格',
                        icon:icon3
                    },
                    ]
                },
                { 
                    title:'流程图',
                    subTitle: '',
                    flag: 'bid_flow',
                    choose:[
                    {
                        key: 0,
                        title: '无流程',
                        subTitle:'',
                        icon:icon7
                    },
                    {
                        key: 1,
                        title: '有流程',
                        subTitle:'',
                        icon:icon8
                    }
                    
                ]
                }
            ]
        }
    }
    handleInput(value: number){
        const { bid_layout, bid_table, bid_flow } = this.stpeOneOption.params
        this.stpeOneOption.params.write_words  = value
        // 与后端 word_budget.pages_to_words 同口径（fontNum 单位为「万字」）；
        // 旧公式 (value/40)*2.64 写死 660 字/页，已废弃
        this.stpeOneOption.params.fontNum =
            estimateWordCount(value, bid_layout, bid_table, bid_flow) / 10000
    }
}