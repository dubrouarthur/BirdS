// One reversible experiment before the reading. This never writes a score or affects certificates.
import { h, fill, button, icon, s } from "./dom.js";

export const workshops = new Set(["decouvrir/une-idee", "langage/jetons", "usage/consigne",
  "limites/hallucinations", "consomme/electricite", "ethique/cadre", "societe/education", "travail/documents"]);

const el = (cls, ...kids) => h("div", {class:"ax-" + cls}, kids);
const txt = text => h("span", {text});
const strong = text => h("strong", {text});

export async function explore(course, lesson, lang) {
  const id = course + "/" + lesson;
  const fr = lang === "fr", l = (a,b) => fr ? a : b;
  const stage = el("stage"), controls = el("controls");
  controls.setAttribute("role","group");
  controls.setAttribute("aria-labelledby","ax-title");
  const status = h("div", {class:"ax-result", role:"status", "aria-atomic":"true"});
  const feedback = (ok, why, result) => {
    status.classList.toggle("ax-solved",ok);
    fill(status,result && strong(result),txt((ok ? l("Exact. ","Correct. ") : "") + why));
  };
  let title;
  function choices(labels, update, multiple=false) {
    const active = new Set();
    const items = labels.map((label, i) => button(label, () => {
      if (!multiple) active.clear();
      if (active.has(i)) active.delete(i); else active.add(i);
      items.forEach((b,j) => b.setAttribute("aria-pressed", String(active.has(j))));
      update(i, active);
    }, {class:"ax-option", "aria-pressed":"false"}));
    controls.append(...items);
  }
  function slider(label, min, max, value, update, step=1) {
    const field = h("input",{type:"range",min,max,value,step,"aria-label":label});
    const amount = strong("");
    function paint() {
      const value = field.valueAsNumber;
      const shown = update(value);
      field.style.setProperty("--amount", (100*(value-min)/(max-min))+"%");
      amount.textContent = shown;
      field.setAttribute("aria-valuetext",shown);
    }
    field.addEventListener("input",paint);
    controls.append(h("label", {class:"ax-range"},txt(label),amount,field));
    paint();
  }
  if (!workshops.has(id)) {
    const { experiments, simulations } = await import("./experiments.js");
    const simulation = simulations[id]?.(fr);
    if (simulation) {
      const {label, min, max, step, initial, compute} = simulation;
      title = simulation.title;
      // A marked target on ten units, or the actual class of twenty students.
      const scale = {
        "decouvrir/neurones": [10, 5, n=>n+2],
        "limites/calibration": [10, 8, n=>n],
        "societe/inclusion": [20, 0, n=>20-n],
      }[id];
      let paint;
      if (scale) {
        const [total, threshold, filled] = scale;
        const dots = Array.from({length: total}, (_,i)=>h("span",{class: i+1===threshold?"ax-target":""}));
        stage.append(h("div",{class:"ax-dots","aria-hidden":"true"},dots));
        paint = n=>dots.forEach((dot,i)=>dot.classList.toggle("ax-filled",i<filled(n)));
      }
      slider(label,min,max,initial,n=>{
        paint?.(n);
        const [amount,result,explanation] = compute(n);
        feedback(n===simulation.target,explanation,result);
        return amount;
      },step);
    } else {
      const pair = experiments[id];
      if (!pair) return null;
      const [question, left, a, right, b] = pair[fr ? "fr" : "en"];
      title = question;
      choices([left,right], i => feedback(i===pair.answer,i ? b : a,
        i!==pair.answer && l("Réessayez","Try again")));
    }
  } else if (course === "decouvrir") {
    title = l("Quel seuil de poids sépare ces lettres de ces colis ?", "What weight limit separates these letters from these parcels?");
    const weights = [20,40,60,90,120];
    const line = s("path",{d:"M0 3V56",stroke:"currentColor","stroke-width":2,"stroke-linecap":"round"});
    const glyphs = weights.map((w,i) => s("g",{transform:"translate("+(w*2+10)+" 29)"},
      s("path",{d:i<3?"M-12 -8H12V8H-12ZM-12 -8L0 1L12 -8":"M0 -13L12 -6V7L0 14L-12 7V-6ZM-12 -6L0 1L12 -6M0 1V14",
        fill:"none",stroke:"currentColor","stroke-width":2,"stroke-linejoin":"round"}),
      s("text",{y:35,"font-size":11,"text-anchor":"middle",fill:"currentColor",text:w+" g"})));
    stage.append(s("svg",{class:"ax-scale",viewBox:"0 0 280 72","aria-hidden":"true"},...glyphs,line),
      h("span",{class:"ac-sr-inline",text:l("Lettres de 20, 40 et 60 g. Colis de 90 et 120 g.", "Letters weigh 20, 40 and 60 g. Parcels weigh 90 and 120 g.")}));
    slider(l("Une lettre pèse moins de","A letter weighs less than"),10,130,50,n => {
      line.setAttribute("transform","translate("+(n*2+10)+" 0)");
      let score = 0;
      glyphs.forEach((g,i)=>{
        const ok = (weights[i]<n) === (i<3);
        if (ok) score++;
        g.classList.toggle("ax-miss",!ok);
      });
      feedback(score===5,score===5 ? l("Un petit colis de 30 g tromperait encore cette règle.",
        "A small 30 g parcel would still fool this rule.") : n<=60 ? l("Des lettres passent pour des colis. Montez le seuil.",
        "Some letters look like parcels. Raise the threshold.") : l("Des colis passent pour des lettres. Baissez le seuil.",
        "Some parcels look like letters. Lower the threshold."),score+" / 5");
      return n+" g";
    },5);
  } else if (course === "langage") {
    title = l("Quel dictionnaire découpe « chaton chaton chat » en trois jetons ?", "Which vocabulary splits “playing playing play” into three tokens?");
    const word = l("chat","play"), end = l("on","ing");
    stage.append(txt(l("Ici, on ignore les espaces.", "This example ignores spaces.")));
    const tokens = el("tokens");
    stage.append(tokens);
    slider(l("Taille du vocabulaire","Vocabulary size"),1,3,1,n => {
      const root = n===1 ? [word.slice(0,2),word.slice(2)] : [word];
      const full = n===3 ? [word+end] : [...root,end];
      const all = [...full,...full,...root];
      fill(tokens, ...all.map(txt));
      feedback(n===3,n===3 ? l("Chaque mot tient en un seul jeton.","Each word fits in one token.")
        : l("Essayez un dictionnaire plus grand.","Try a larger vocabulary."),all.length+l(" jetons"," tokens"));
      return l(["Petit","Moyen","Grand"][n-1],["Small","Medium","Large"][n-1]);
    });
  } else if (course === "consomme") {
    title = l("Combien peut-on consacrer au refroidissement pour atteindre 110 kWh au total ?", "How much cooling energy brings the total to 110 kWh?");
    const band = el("band",txt(""),txt(""));
    stage.append(txt(l("Les serveurs utilisent 80 kWh.","Servers use 80 kWh.")),band);
    slider(l("Refroidissement","Cooling"),5,40,20,n => {
      band.lastChild.style.width = n/120*100+"%";
      feedback(n===30,Math.round(100*n/(80+n))+l(" % pour le refroidissement.","% goes to cooling."),(80+n)+" kWh");
      return n+" kWh";
    });
  } else if (course === "travail") {
    title = l("Combien de places faut-il réserver pour que la diapositive affiche 75 % de remplissage ?", "How many bookings make the slide show 75% full?");
    const pages = el("pages");
    stage.append(pages);
    slider(l("Places réservées","Seats booked"),0,40,24,n => {
      fill(pages,el("paper",strong(l("Note","Memo")),txt(l("Il reste ","There are ")+(40-n)+l(" places sur 40."," seats left out of 40."))),
        el("paper",strong(l("Diapositive","Slide")),txt(n*2.5+l(" % de remplissage","% full")),h("progress",{max:40,value:n,"aria-label":l("Réservations","Bookings")})));
      feedback(n===30,l("La note et le graphique dépendent du même chiffre. Vérifiez les deux.",
        "The memo and chart share a figure. Check both."));
      return n+" / 40";
    },2);
  } else if (course === "societe") {
    title = l("L’IA propose 6 carreaux blancs pour 12 bleus. Combien en faut-il vraiment ?", "AI suggests 6 white tiles for 12 blue ones. How many white tiles do you need?");
    const blocks = Array.from({length:4},()=>el("group",Array.from({length:5},()=>txt(""))));
    stage.append(txt(l("Chaque motif a 3 bleus et 2 blancs.","Each pattern has 3 blue and 2 white tiles.")),el("groups",blocks));
    slider(l("Motifs répétés","Pattern repeats"),1,4,1,n=>{
      blocks.forEach((b,i)=>b.classList.toggle("ax-on",i<n));
      feedback(n===4,n===4 ? l("Il en faut 4 × 2 = 8. L’IA s’est trompée.",
        "You need 4 × 2 = 8. The AI was wrong.") : l("Allez jusqu’à 12 bleus pour vérifier.","Try reaching 12 blue tiles."),
        3*n+l(" bleus, "," blue, ")+2*n+l(" blancs"," white"));
      return n+" / 4";
    });
  } else if (course === "usage") {
    title = l("Que manque-t-il à cette consigne pour que Bird rédige une invitation au concert ?", "What details does Bird need to draft a concert invitation?");
    const prompt = strong("");
    stage.append(prompt);
    function draw(i,active) {
      const has = n=>active.has(n);
      prompt.textContent = "Invite" + (has(0)?l(" les parents"," parents"):l(" des gens"," people")) +
        (has(1)?l(" au concert"," to the concert"):"") + (has(2)?l(" vendredi à 18 h"," on Friday at 6 pm"):"") +
        (has(3)?l(" à l’école"," at school"):"") + ".";
      feedback(active.size===4,active.size===4 ? l("Bird peut rédiger l’invitation.","Bird can draft the invitation.")
        : l("Ajoutez les détails manquants.","Add the missing details."),active.size+" / 4");
    }
    draw(null,new Set());
    choices([l("Public","Audience"),l("Sujet","Event"),l("Horaire","Time"),l("Lieu","Venue")],draw,true);
  } else if (course === "ethique") {
    title = l("Comment permettre à Lina et à Sam de réserver un livre ?", "Which service lets both Lina and Sam reserve a book?");
    stage.append(txt(l("La bibliothèque teste une appli. Lina n’a pas de smartphone. Sam ne peut pas se déplacer.",
      "The library is testing an app. Lina has no smartphone. Sam cannot travel.")));
    choices([l("Appli seule","App only"),l("Sur place","In person"),l("Les deux","Both")], i=>{
      feedback(i===2,[l("Lina est exclue.","Lina is excluded."),l("Sam est exclu.","Sam is excluded."),
        l("Lina réserve sur place et Sam utilise l’appli.","Lina can book in person and Sam can use the app.")][i],i===2?"2 / 2":"1 / 2");
    });
  } else {
    title = l("Quel détail l’IA a-t-elle inventé en résumant cette annonce ?", "Which detail did the AI invent when summarising this notice?");
    stage.append(txt(l("Annonce du musée · Samedi, ouverture à 10 h. Visite gratuite sur réservation.",
      "Museum notice · Saturday, opens at 10 am. Free tours with a reservation.")));
    choices([l("Samedi","Saturday"),l("À 10 h","At 10 am"),l("Sans réservation","No booking needed")],i=>{
      feedback(i===2,i===2?l("La visite est gratuite mais il faut réserver.",
        "The free tour still requires a booking.")
        :l("Ce détail figure dans l’annonce. Vérifiez la condition d’entrée.","That detail is in the notice. Check the entry requirement."));
    });
  }
  if (fr) title = title.replace(/ (?=[?%€]|(?:k?Wh|Go|W|L|min|h)\b)/g,"\u00a0");
  return h("section",{id:"ac-explore",class:"ax-lab","aria-labelledby":"ax-title"},
    h("div",{class:"ax-kicker"},icon("spark"), l("À vous d’essayer","Try it")),
    h("h2",{id:"ax-title",text:title}),stage,controls,status);
}
