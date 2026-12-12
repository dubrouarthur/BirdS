// A direct follow-up uses the same isolated source as the explicit Edit button. Only
// consider the immediately preceding exchange. The server independently checks intent.
const generatedPhoto = /^bird-image-[0-9a-f]{8}-v\d{1,3}\.jpg$/;
const notPhotoEdit = /\b(?:comment|how|why|pourquoi|ne|pas|sans envoyer|don't|do not|never|sans retoucher|analyse\w*|analyz\w*|explique\w*|explain|decris|describe|ocr|texte?|reponse|answer|mail|message|prompt|legende|caption|conseils?|instructions?|code|pdf|pptx?|docx?|xlsx?|word|excel|powerpoint|diapo\w*|slides?|presentations?|documents?|tableaux?|charts?|table|site|website|classeur|spreadsheet|rapport|report|v(?:ersion)?\s*\d+|premiere|first)\b/;
const editPhoto = [
  /^(?:retouche|regenere|regenerate|transforme|transform|turn (?:me|it|this|my)|cartoonize|passe)\b.{0,50}\b(?:image|photo|portrait|picture|poster|affiche|moi|me|le|la|ca|it|cartoon|dessin anime|manga|anglais|english|noir et blanc)\b/,
  /^(?:(?:ameliore[ -]le[, ]+)?(?:mets?|place|ajoute|put|move|show)[ -](?:le|la|moi|les|me|it|him|her|them|the (?:pilot|person)|le pilote) (?:dans|sur|devant|en|au|a|avec|in|inside|at|on|into|with)|(?:garde|conserve|keep) (?:le meme|la meme|the same) (?:pilote|personne|sujet|personnage|visage|pilot|person|subject|character|face))\b/,
  /^(?:ameliore|recadre|change|modifie|edit|improve|enhance|crop|translate|traduis|rends?|make)\b.{0,45}\b(?:lumineu\w*|realiste|realistic|brighter|image|photo|picture|poster|affiche|portrait|fond|background|contraste|contrast|nettete|eclairage|lighting)\b/,
  /^(?:ameliore|recadre|eclaircis|enhance|improve|crop|brighten)[ -](?:le|la|ca|it|this)[.! ]*$/,
  /^(?:floute|change|remplace|supprime|enleve|remove|blur|replace|add|ajoute)\b.{0,36}\b(?:fond|arriere.plan|background|lunettes|glasses|chapeau|hat)\b/,
];

// Short directions only refer to the last generated result, never to an unrelated upload.
const art=/^(?:(?:(?:dans (?:un|le) |en )?style|a la maniere|in the style)(?: *: *| +)[a-z0-9'-]+(?: [a-z0-9'-]+){0,5}|in an?(?: [a-z0-9'-]+){1,5} style|plus realiste|more realistic|au coucher du soleil|at sunset|en (?:aquarelle|noir et blanc)|in (?:watercolou?r|black and white))[.! ]*$/;
// An explicit visual request must point to a subject in the reference, not a stranger.
const renders = [
  /^(?:genere|dessine|represente|imagine|montre|illustre|cree) (?:cette personne|cet homme|cette femme|ce personnage|ce sujet) (?:assise?|debout|allongee?|a|dans|devant|sur|au|aux|en|avec|sous|pres de)\b/,
  /^(?:generate|draw|render|depict|illustrate) this (?:person|woman|man|character|subject) (?:sitting|seated|standing|lying|in|on|at|by|with|under|near)\b/,
  /^(?:(?:fais|faites|cree|genere|realise)(?:[ -]moi)?|(?:peux[ -]tu|pouvez[ -]vous) (?:me )?(?:faire|creer|generer|realiser)) une? (?:rendu|portrait|photo|image)(?: (?:(?:ultra|hyper|photo)[ -]?)?realiste)? de (?:moi|nous|cet homme|cette (?:personne|femme|photo)|ce (?:visage|portrait|sujet)|la personne (?:de|sur) (?:la|cette) photo)\b/,
  /^(?:place|installe|mets?) (?:cette personne|cet homme|cette femme) (?:(?:assise?|debout) )?(?:a|dans|devant|sur|au|en)\b/,
  /^(?:(?:can|could) you )?(?:make|create|generate) an? (?:(?:(?:ultra|hyper|photo)[ -]?)?realistic )?(?:render(?:ing)?|portrait|photo|picture|image) of (?:me|us|this (?:person|man|woman|face|photo|subject)|the person in (?:the|this) (?:photo|picture))\b/,
  /^(?:put|place|show) this person (?:(?:sitting|seated|standing) )?(?:at|in|on|by)\b/,
];

const pose=/^(?:(?:cette (?:personne|femme)|cet homme) (?:assise?|debout|allongee?|a genoux) (?:a|dans|devant|sur|au|aux|en|avec|sous|pres de)|this (?:person|woman|man) (?:sitting|seated|standing|lying) (?:in|on|at|by|with|under|near)) [a-z0-9][a-z0-9'-]*(?: [a-z0-9'-]+){0,7}[.! :]*$/;
export function editIntent(words, generated=false, attached=false) {
  const prompt = words.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/’/g, "'")
    .replace(/\s+/g, " ").trim().replace(/^(?:et |and )?(?:maintenant |now )?(?:stp |please )?/, "");
  if (notPhotoEdit.test(prompt)) return false;
  if ((attached && pose.test(prompt)) || renders.some(re => re.test(prompt))) {
    // “A portrait of me in a few words” asks for text. Never auto-select a photo for it.
    return !/\b(?:jamais|sans|aucun\w*|not|without|description|decrire|describing|tutorial|tuto\w*|mots?|lignes?|redig\w*|ecrit\w*|words?|lines?|written|write|prose|poem\w*)\b/.test(prompt);
  }
  return !/^make (?:a|an|another|new) /.test(prompt) &&
    !/\b(?:nouvelle|nouveau|autre|new|another) (?:photo|image|portrait|picture)\b/.test(prompt) &&
    (editPhoto.some(re => re.test(prompt)) || generated && art.test(prompt) &&
      !/\b(?:redaction|ecriture|writing|css|email|version|article|letter|lettre|resume|conseil)\b/.test(prompt));
}

export function photoFollowUp(conv, words, sent, lang) {
  if (conv.repo || conv.project || conv.studio || conv.canvas?.active) return null;
  const [user, answer] = conv.turns.slice(-2);
  if (user?.role !== "user" || answer?.role !== "assistant" || user.hidden || answer.hidden ||
      user.shared || answer.shared || answer.answer?.canvas) return null;
  const files = Array.isArray(answer.files) ? answer.files : [];
  const generated = files.some(f => generatedPhoto.test(f?.name));
  if (files.length && !generated || !editIntent(words,generated)) return null;
  const owner = generated ? answer : user;
  const sources = generated ? files : user.images || [];
  if (!owner.id || !sources.length) return null;
  if (sources.length !== 1) return { error: lang === "en" ?
    "Choose Edit under the picture you want to change." : "Choisissez « Retoucher » sous l’image à modifier." };
  const name = sources[0]?.name;
  const uploaded = sent.get(owner)?.[0];
  const available = generated ? files[0].data : uploaded?.name === name && uploaded?.url;
  if (!name || !available) return { error: lang === "en" ?
    "Reattach the original picture to edit it." : "Joignez de nouveau l’image d’origine pour la retoucher." };
  return { scope: { kind: "photo", source: owner.id, name, index: 0 } };
}
