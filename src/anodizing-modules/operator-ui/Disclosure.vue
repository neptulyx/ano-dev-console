<script setup>
import { ref, watch } from 'vue';
import Accordion from 'openvue/accordion';
import AccordionContent from 'openvue/accordioncontent';
import AccordionHeader from 'openvue/accordionheader';
import AccordionPanel from 'openvue/accordionpanel';

const props = defineProps({ open: Boolean, toggleId: String, toggleKey: [String, Number] });
const emit = defineEmits(['toggle']);
const active = ref(props.open ? 'content' : undefined);
watch(() => props.open, open => { active.value = open ? 'content' : undefined; });
</script>

<template>
  <Accordion class="operator-disclosure" v-model:value="active" @update:value="emit('toggle', $event === 'content')">
    <AccordionPanel value="content">
      <AccordionHeader :data-ui="toggleId" :data-ui-key="toggleKey"><slot name="heading" /></AccordionHeader>
      <AccordionContent><slot /></AccordionContent>
    </AccordionPanel>
  </Accordion>
</template>
