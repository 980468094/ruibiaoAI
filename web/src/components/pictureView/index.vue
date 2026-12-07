<template>
	<div class="img-info-head">
		<el-dialog class="my-custom-dialog" :append-to-body="false"  style="border-radius: 10px;height: 95vh;" :title="title" v-model="dialogVisiable" width="30%" top="0" @opened="modalOpened" @close="closeDialog">
			<img :src="imgUrl" style="width: 100%;height: 90vh;"></img>
		</el-dialog>
	</div>
</template>

<script setup>
import {  computed, ref } from 'vue';
const emit = defineEmits(['viewImg']);
const props = defineProps({
	modelValue: {
		type: Boolean,
		default: false,
		required: true,
	},
    imgUrl:{
        type: String,
    },
    title:{
        type: String,
    }
});
const radio1 = ref('1')
const dialogVisiable = computed({
	get() {
		return props.modelValue;
	},
    set(newVal) {
		emit('update:modelValue', newVal);
	}
});


/** 编辑头像 */
function editCropper() {
	dialogVisiable.value = true;
}


/** 关闭窗口 */
function closeDialog() {
	dialogVisiable.value = true;
}



</script>

<style lang="scss" scoped>
:deep(.my-custom-dialog .el-dialog__body){
    padding: 0px 20px 20px 20px!important;
    max-height:calc(90vh - 20px)!important;
    border: 1px solid #99999940;
    border-radius: 5px;
}
</style>

