import { defineStore } from 'pinia';
import { BsSetStates } from './interface';
/**
 * 标书信息
 * @methods documentInfo 设置标书信息
 */
export const documentInfo = defineStore('documentInfo', {
    state: (): BsSetStates => ({
      task_id: '',
      task_name: '',
      file_id: '',
      file_ids: [],
      rightList: [],
      clientSides: {},
      tableData: [],
      currentNode: {},
      selectedChapterId: undefined,
      bid_type: undefined
    }),
    actions: {
      // 设置当前选中的章节ID
      setSelectedChapterId(id: number) {
        this.selectedChapterId = id;
      },
      setTableData(str: any) {
        this.tableData = str;
      }
    }
});
