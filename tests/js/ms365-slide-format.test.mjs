import assert from "node:assert/strict";
import { test } from "node:test";

import { slideFormat } from "../../microsoft365/action-preview.js";

const orange={background:"#C44D00"}, georgia={font:"Georgia"}, photo={photo:true};

test("the reported request edits one slide in French and English and requires a local file",()=>{
  for(const prompt of [
    "je veux que la slide soit orange avec une police de texte Georgia, et la photo d'une paire de Jumping Hermès",
    "Make the slide orange with Georgia font and a photo of a pair of Hermès Jumping boots",
    "Peux-tu mettre cette diapositive en orange, avec une police Georgia et une image des bottes ?",
    "Mets la diapo sélectionnée en orange avec du texte en « Georgia » et ajoute une photo d’une paire de bottes.",
    "Could you make the current slide orange with a Georgia font and add a photo of boots, please?",
  ])assert.deepEqual(slideFormat(prompt),{...orange,...georgia,...photo},prompt);
});

test("omit any option not explicitly requested",()=>{
  for(const [prompt,expected] of [
    ["Mets la diapositive en orange.",orange],
    ["Je voudrais que cette slide soit orange !",orange],
    ["Change le fond de la slide en orange",orange],
    ["Set this slide’s background to orange",orange],
    ["Make the selected slide orange",orange],
    ["Change la police de la diapo active en Georgia",georgia],
    ["Set the font of this slide to Georgia",georgia],
    ["Use Georgia font on the current slide",georgia],
    ["Mets la slide en orange avec une police Georgia", {...orange,...georgia}],
    ["Make the slide orange and add a picture", {...orange,...photo}],
    ["Ajoute une photo de bottes sur cette diapo",photo],
    ["Insère sur la slide en cours une image",photo],
    ["Add a picture of boots to this slide",photo],
  ])assert.deepEqual(slideFormat(prompt),expected,prompt);
});

test("the local shortcut never drops an unsupported edit or assumes a new or different target",()=>{
  for(const prompt of [
    null,{},42,"","Georgia","Mets un fond orange","Change la police en Georgia",
    "Add an orange slide","Ajoute la slide orange", "Crée une nouvelle slide orange",
    "Ajoute une slide avec une photo", "Ajoute la slide photo", "Make another slide orange",
    "Set slide 2 to orange", "Make all the slides orange", "Mets cette slide et la diapo suivante en orange",
    "Make the slide title orange","Mets le texte de la slide en orange", "Turn the slide photo orange",
    "Change la diapo en orange ou bleu","Make the slide orange or red",
    "Make this slide orange without a photo","Mets la diapo en orange mais pas en Georgia",
    "Mets la diapo en orange avec une photo de bottes puis supprime le titre",
    "Make this slide orange with a photo of boots and remove the title",
    "Make this slide orange with a photo of boots don't change the font",
    "Make this slide orange, change its title","Apply Georgia font to this slide and use Arial font",
    "Set this slide to orange and orange","Ajoute une photo sur cette slide et une image",
    "Is this slide orange?", "Comment mettre la diapo en orange ?", "Mets la diapo en orange\nEt le texte en rouge.",
    "Make @ orange","Make this slide orange with a photo of https://example.invalid/logo.png",
  ])assert.equal(slideFormat(prompt),null,String(prompt));
});
