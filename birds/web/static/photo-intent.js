export const generatedPhoto = /^bird-image-([0-9a-f]{8})-v(\d{1,3})\.jpg$/;
const notPhotoEdit = /\b(?:comment|how|why|pourquoi|ne|pas|sans envoyer|don't|do not|never|sans retoucher|analyse\w*|analyz\w*|explique\w*|explain|decris|describe|ocr|texte?|reponse|answer|mail|message|prompt|legende|caption|conseils?|instructions?|code|pdf|pptx?|docx?|xlsx?|word|excel|powerpoint|diapo\w*|slides?|presentations?|documents?|tableaux?|charts?|table|site|website|classeur|spreadsheet|rapport|report|v(?:ersion)?\s*\d+|premiere|first)\b/;
const editPhoto = [
  /^(?:retouche|regenere|regenerate|transforme|transform|turn (?:me|it|this|my)|cartoonize|passe)\b.{0,50}\b(?:image|photo|portrait|picture|poster|affiche|moi|me|le|la|ca|it|cartoon|dessin anime|manga|anglais|english|noir et blanc)\b/,
  /^(?:(?:ameliore[ -]le[, ]+)?(?:mets?|place|ajoute|put|move|show)[ -](?:le|la|moi|les|me|it|him|her|them|the (?:pilot|person)|le pilote) (?:dans|sur|devant|en|au|a|avec|in|inside|at|on|into|with)|(?:garde|conserve|keep) (?:le meme|la meme|the same) (?:pilote|personne|sujet|personnage|visage|pilot|person|subject|character|face))\b/,
  /^(?:ameliore|recadre|change|modifie|edit|improve|enhance|crop|translate|traduis|rends?|make)\b.{0,45}\b(?:lumineu\w*|realiste|realistic|brighter|image|photo|picture|poster|affiche|portrait|fond|background|contraste|contrast|nettete|eclairage|lighting)\b/,
  /^(?:ameliore|recadre|eclaircis|enhance|improve|crop|brighten)[ -](?:le|la|ca|it|this)[.! ]*$/,
  /^(?:floute|change|remplace|supprime|enleve|remove|blur|replace|add|ajoute)\b.{0,36}\b(?:fond|arriere.plan|background|lunettes|glasses|chapeau|hat)\b/,
];

const art=/^(?:(?:(?:dans (?:un|le) |en )?style|a la maniere|in the style)(?: *: *| +)[a-z0-9'-]+(?: [a-z0-9'-]+){0,5}|in an?(?: [a-z0-9'-]+){1,5} style|plus realiste|more realistic|au coucher du soleil|at sunset|en (?:aquarelle|noir et blanc)|in (?:watercolou?r|black and white))[.! ]*$/;
const renders = [
  /^(?:genere|dessine|represente|imagine|montre|illustre|cree) (?:cette personne|cet homme|cette femme|ce personnage|ce sujet) (?:assise?|debout|allongee?|a|dans|devant|sur|au|aux|en|avec|sous|pres de)\b/,
  /^(?:generate|draw|render|depict|illustrate) this (?:person|woman|man|character|subject) (?:sitting|seated|standing|lying|in|on|at|by|with|under|near)\b/,
  /^(?:(?:fais|faites|cree|genere|realise)(?:[ -]moi)?|(?:peux[ -]tu|pouvez[ -]vous) (?:me )?(?:faire|creer|generer|realiser)) une? (?:rendu|portrait|photo|image)(?: (?:(?:ultra|hyper|photo)[ -]?)?realiste)? de (?:moi|nous|cet homme|cette (?:personne|femme|photo)|ce (?:visage|portrait|sujet)|la personne (?:de|sur) (?:la|cette) photo)\b/,
  /^(?:place|installe|mets?) (?:cette personne|cet homme|cette femme) (?:(?:assise?|debout) )?(?:a|dans|devant|sur|au|en)\b/,
  /^(?:(?:can|could) you )?(?:make|create|generate) an? (?:(?:(?:ultra|hyper|photo)[ -]?)?realistic )?(?:render(?:ing)?|portrait|photo|picture|image) of (?:me|us|this (?:person|man|woman|face|photo|subject)|the person in (?:the|this) (?:photo|picture))\b/,
  /^(?:put|place|show) this person (?:(?:sitting|seated|standing) )?(?:at|in|on|by)\b/,
];

const pose=/^(?:(?:cette (?:personne|femme)|cet homme) (?:assise?|debout|allongee?|a genoux) (?:a|dans|devant|sur|au|aux|en|avec|sous|pres de)|this (?:person|woman|man) (?:sitting|seated|standing|lying) (?:in|on|at|by|with|under|near)) [a-z0-9][a-z0-9'-]*(?: [a-z0-9'-]+){0,7}[.! :]*$/;
const normalized = words => words.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/’/g, "'")
    .replace(/\s+/g, " ").trim().replace(/^(?:et |and )?(?:maintenant |now )?(?:stp |please )?/, "");
const original = /^(?:retouche|transforme?|modifie|ameliore|recadre|edit|improve|crop) (?:l'originale?|(?:l'image|la photo|le portrait|l'affiche) (?:originale?|d'origine)|(?:the |my )?original (?:image|photo|picture|portrait|poster))(?=[.,! ]|$)/;
const scene = [
  /^(?:ils?|elles?) (?:maintenant )?(?:(?:boi[st]|boivent|tient|tiennent|prend|prennent) (?:un |une |le |la |du |des |de l')?(?:cafe|the|chocolat|verre|tasse|jus|eau|limonade|vin|biere|lait|livre|bouquet|fleurs)|porte(?:nt)? (?:un |une |des |son |sa |ses )?(?:veste|robe|pull|pantalon|lunettes|chapeau|casquette|chemise|manteau|foulard|costume|maquillage)s?|(?:(?:est|sont) (?:assis|assise|debout|allongee?|maquillee?|habillee?)s?|marche(?:nt)?) (?:a|au|dans|devant|sur|en|avec|sous|pres|dehors|face))\b/,
  /^(?:he|she|they)(?:'s|'re| is| are)? (?:now )?(?:(?:drink|hold)(?:s|ing)? (?:a |an |the |some )?(?:coffee|tea|chocolate|glass|cup|juice|water|lemonade|wine|beer|milk|book|bouquet|flowers)|wear(?:s|ing)? (?:a |an |their |her |his )?(?:[a-z]+ ){0,2}(?:jacket|dress|sweater|pants|glasses|hat|cap|shirt|coat|scarf|suit|makeup)|(?:walking|sitting|standing) (?:at|in|by|on|with|under|near|outside))\b/,
];
const notScene = /[?？]|\b(?:sans|non|no|not|never|without|jamais|aucun\w*|decri\w*|descrip\w*|ecri\w*|redig\w*|corrig\w*|tradui\w*|resum\w*|dialogue|histoire|raconte|phrases?|mots?|poem\w*|recit|avis|write|writing|words?|story|correct|translate|summari\w*|advice|tell|what|when|where|version\w*|original\w*|previous|precedent\w*|https?|quels?|quelles? (?:est|sont|couleur|marque|heure)|combien|quand|est.ce que|que faire|tous les|chaque|daily|every|nouve(?:au|lle)|autre|new|another|redaction|donne|propose|trouve|aide|liste|parle|dis.moi|meaning|explain|lyrics|suggest|help|can you|could you)\b/;
export function editIntent(words, generated=false, attached=false) {
  const prompt = normalized(words);
  if (notPhotoEdit.test(prompt)) return false;
  if (generated && prompt.length <= 280 && scene.some(re => re.test(prompt))) return !notScene.test(prompt);
  if ((attached && pose.test(prompt)) || renders.some(re => re.test(prompt))) {
    // Exclude written portraits.
    return !/\b(?:jamais|sans|aucun\w*|not|without|description|decrire|describing|tutorial|tuto\w*|mots?|lignes?|redig\w*|ecrit\w*|words?|lines?|written|write|prose|poem\w*)\b/.test(prompt);
  }
  return !/^make (?:a|an|another|new) /.test(prompt) &&
    !/\b(?:nouvelle|nouveau|autre|new|another) (?:photo|image|portrait|picture)\b/.test(prompt) &&
    (editPhoto.some(re => re.test(prompt)) || generated && original.test(prompt) || generated && art.test(prompt) &&
      !/\b(?:redaction|ecriture|writing|css|email|versions?|article|letter|lettre|resume|conseil|style de vie|formal|formel\w*|prose|communication|litteraire)\b/.test(prompt));
}

const bytes = /^[A-Za-z0-9+/]+={0,2}$/;
const photoURL = /^data:image\/(?:jpeg|png|webp);base64,[A-Za-z0-9+/]+={0,2}$/;
const visible = t => t && !t.hidden && !t.shared;
export const attachOriginal = lang => lang === "en" ? "Reattach the original picture." : "Joignez de nouveau l’image d’origine.";

export function photoSource({turns}, scope, sent, user) {
  const {source, name, index} = scope || {};
  if (!source && name && index === 0 && sent.get(scope)?.[0]?.name === name && photoURL.test(sent.get(scope)[0].url)) return scope;
  if (!source || !name || !Number.isInteger(index) || index < 0) return;
  const [owner, duplicate] = turns.filter(t => t.id === source);
  if (!visible(owner) || duplicate || (user && turns.includes(user) && turns.indexOf(owner) >= turns.indexOf(user))) return;
  const made = owner.role === "assistant";
  const f = made ? owner.files?.[index] : sent.get(owner)?.[index];
  if (f?.name === name && (made ? generatedPhoto.test(name) && bytes.test(f.data || "") :
    owner.role === "user" && owner.images?.[index]?.name === name && photoURL.test(f.url))) return owner;
}

export function photoFollowUp(conv, words, sent, lang) {
  if (conv.repo || conv.project || conv.studio || conv.canvas?.active) return null;
  const { turns } = conv;
  const [user, answer] = turns.slice(-2);
  if (!visible(user) || !visible(answer) || user.role !== "user" || answer.role !== "assistant" ||
      answer.answer?.canvas) return null;
  const files = Array.isArray(answer.files) ? answer.files : [];
  const made = files.some(f => generatedPhoto.test(f?.name));
  const prior = !files.length && user.scope?.kind === "photo" && user.scope;
  if (files.length && !made || prior && /[?？]/.test(words) || !editIntent(words, made || prior)) return null;
  const choose = { error: lang === "en" ? "Choose Edit under the image or attach it again." : "Choisissez « Retoucher » sous l’image ou joignez-la de nouveau." };
  let owner = prior ? photoSource(conv, prior, sent, user) : made ? answer : user;
  let index = prior?.index ?? 0;
  const lost = { error: attachOriginal(lang), lost: true };
  if (!owner) return generatedPhoto.test(prior.name) ? choose : lost;
  const generated = owner.role === "assistant";
  if (prior && !generated && !editIntent(words)) return choose;
  if (owner === prior) return {scope: prior};
  const sources = generated ? owner.files : owner.images;
  if (!prior && (!owner.id || !sources?.length)) return null;
  if (!prior && sources.length !== 1) return choose;
  let name = sources?.[index]?.name;
  if (generated && original.test(normalized(words))) {
    name = name.replace(/-v\d+\.jpg$/, "-v1.jpg");
    const hits = [];
    for (const t of turns) if (t.role === "assistant" && visible(t))
      t.files?.forEach((f,i) => { if (f?.name === name) hits.push([t,i]); });
    [owner, index] = hits[0] || [];
    if (hits.length !== 1 || !owner.id || !owner.files[index].data) return { error: lang === "en" ?
      "Original unavailable. Attach it again." : "Original indisponible. Joignez-le de nouveau." };
  }
  const scope = { kind: "photo", source: owner.id, name, index };
  if (!photoSource(conv, scope, sent, prior && user)) return lost;
  if (prior && generated && !editIntent(words)) scope.follow = lang;
  return { scope };
}
