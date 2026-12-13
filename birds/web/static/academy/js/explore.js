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
  const status = h("div", {class:"ax-result", role:"status", "aria-atomic":"true"});
  const note = (...parts) => fill(status, ...parts);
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
        note(strong(result),txt(explanation));
        return amount;
      },step);
    } else {
      const pair = experiments[id]?.[fr ? 0 : 1];
      if (!pair) return null;
      const [question, left, a, right, b] = pair;
      title = question;
      const hint = txt(l("Essayez les deux options et comparez.", "Try both options and compare."));
      choices([left,right], i => note(txt(i ? b : a)));
      stage.append(hint);
      stage.classList.add("ax-hint");
    }
  } else if (course === "decouvrir") {
    title = l("Quel seuil sépare les lettres des colis ?", "Where would you draw the line between letters and parcels?");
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
      note(strong(score+" / 5"), txt(score===5 ? l("Tout est bien trié. Un petit colis de 30 g tromperait encore cette règle.",
        "All sorted. A small 30 g parcel would still fool this rule.") : n<=60 ? l("Des lettres passent pour des colis. Montez le seuil.",
        "Some letters look like parcels. Raise the threshold.") : l("Des colis passent pour des lettres. Baissez le seuil.",
        "Some parcels look like letters. Lower the threshold.")));
      return n+" g";
    },5);
  } else if (course === "langage") {
    title = l("Combien de jetons pour « chaton chaton chat » ?", "How many tokens for “playing playing play”?");
    const word = l("chat","play"), end = l("on","ing");
    stage.append(txt(l("Ce petit dictionnaire ignore les espaces.", "This toy vocabulary ignores spaces.")));
    const tokens = el("tokens");
    stage.append(tokens);
    slider(l("Taille du vocabulaire","Vocabulary size"),1,3,1,n => {
      const root = n===1 ? [word.slice(0,2),word.slice(2)] : [word];
      const full = n===3 ? [word+end] : [...root,end];
      const all = [...full,...full,...root];
      fill(tokens, ...all.map(txt));
      note(strong(all.length+l(" jetons"," tokens")),txt(n===3 ? l("Le même texte tient en moins de morceaux.","The same text fits into fewer pieces.")
        : l("Agrandissez le dictionnaire pour réunir les morceaux.","Expand the vocabulary to join pieces.")));
      return l(["Petit","Moyen","Grand"][n-1],["Small","Medium","Large"][n-1]);
    });
  } else if (course === "consomme") {
    title = l("Gardez le même calcul. Que change le refroidissement ?", "Same computation. How much does cooling cost in energy?");
    const band = el("band",txt(""),txt(""));
    stage.append(txt(l("Exemple sur une heure. Les serveurs utilisent 80 kWh.","One-hour example. Servers use 80 kWh.")),band);
    slider(l("Refroidissement","Cooling"),5,40,20,n => {
      band.lastChild.style.width = n/120*100+"%";
      note(strong((80+n)+" kWh"),txt(l("dont ","of which ")+Math.round(100*n/(80+n))+l(" % pour le refroidissement.","% goes to cooling.")));
      return n+" kWh";
    });
  } else if (course === "travail") {
    title = l("Un chiffre change. Quels documents faut-il corriger ?", "One figure changes. Which documents need updating?");
    const pages = el("pages");
    stage.append(pages);
    slider(l("Places réservées","Seats booked"),0,40,24,n => {
      fill(pages,el("paper",strong(l("Note","Memo")),txt(l("Il reste ","There are ")+(40-n)+l(" places sur 40."," seats left out of 40."))),
        el("paper",strong(l("Diapositive","Slide")),txt(n*2.5+l(" % de remplissage","% full")),h("progress",{max:40,value:n,"aria-label":l("Réservations","Bookings")})));
      note(l("Le texte et le graphique utilisent la même source. Vérifiez les deux avant l’envoi.",
        "The text and chart share a source. Check both before sending."));
      return n+" / 40";
    },2);
  } else if (course === "societe") {
    title = l("Combien font trois quarts de douze ?", "What is three quarters of twelve?");
    const blocks = Array.from({length:4},()=>el("group",txt(""),txt(""),txt("")));
    stage.append(el("groups",blocks));
    slider(l("Groupes de trois","Groups of three"),0,4,1,n=>{
      blocks.forEach((b,i)=>b.classList.toggle("ax-on",i<n));
      note(strong(n+" × 3 = "+(n*3)),txt(n===3 ? l("Exact. Expliquez maintenant pourquoi chaque groupe contient trois points.",
        "Yes. Now explain why each group contains three dots.") : l("Prenez trois des quatre groupes égaux.","Take three of the four equal groups.")));
      return n+" / 4";
    });
  } else if (course === "usage") {
    title = l("Aidez Bird à écrire une invitation.", "Help Bird write an invitation.");
    const prompt = strong("");
    stage.append(prompt);
    function draw(i,active) {
      const has = n=>active.has(n);
      prompt.textContent = "Invite" + (has(0)?l(" les parents"," parents"):l(" des gens"," people")) +
        (has(1)?l(" au concert de l’école"," to the school concert"):"") + (has(2)?l(" vendredi à 18 h"," on Friday at 6 pm"):"") + ".";
      note(active.size===3 ? l("Le public, le sujet et l’heure sont précisés. Il manque encore le lieu.",
        "We know who, what and when. We still need a venue.") : l("Ajoutez ou retirez un détail pour modifier la consigne.",
        "Add or remove details to change the prompt."));
    }
    draw(null,new Set());
    choices([l("Public","Audience"),l("Sujet","Event"),l("Horaire","Time")],draw,true);
  } else if (course === "ethique") {
    title = l("Qui peut encore réserver un livre ?", "Who can still reserve a book?");
    stage.append(txt(l("La bibliothèque teste une appli. Lina n’a pas de smartphone. Sam ne peut pas se déplacer.",
      "The library is testing an app. Lina has no smartphone. Sam cannot travel.")));
    choices([l("Appli seule","App only"),l("Sur place","In person"),l("Les deux","Both")], i=>{
      note(strong(i===2?"2 / 2":"1 / 2"),txt([l("Lina est exclue.","Lina is excluded."),l("Sam est exclu.","Sam is excluded."),
        l("Les deux peuvent réserver. Garder une alternative réduit l’exclusion.","Both can book. Keeping an alternative improves access.")][i]));
    });
  } else {
    title = l("Repérez le détail inventé dans la réponse.", "Spot the invented detail in the answer.");
    stage.append(txt(l("Annonce du musée · Samedi, ouverture à 10 h. Visite gratuite sur réservation.",
      "Museum notice · Saturday, opens at 10 am. Free tours with a reservation.")));
    choices([l("Samedi","Saturday"),l("À 10 h","At 10 am"),l("Sans réservation","No booking needed")],i=>{
      note(i===2?l("Exact. La gratuité n’annule pas la réservation. Le reste de la réponse peut être correct.",
        "Correct. Free admission still requires a booking. The rest of the answer may be accurate.")
        :l("Ce détail figure dans l’annonce. Vérifiez la condition d’entrée.","That detail is in the notice. Check the entry requirement."));
    });
  }
  return h("section",{id:"ac-explore",class:"ax-lab","aria-labelledby":"ax-title"},
    h("div",{class:"ax-kicker"},icon("spark"), l("À vous d’essayer","Try it")),
    h("h2",{id:"ax-title",text:title}),stage,controls,status);
}
