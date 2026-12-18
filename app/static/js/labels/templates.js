/* Modèles intégrés (repris de l'ancien éditeur). Schéma : {canvas, blocks}, en mm.
   group : "generic" | "gridfinity" | "facade" | "face".
   Les façades de tiroir vivent dans facades.json, lu aussi par le serveur (modèle créé au premier usage). */
export const TEMPLATES = {
    tiroir_simple: {
        label:'Tiroir simple', group:'generic', canvas:{w:60,h:25,bg:'#ffffff'},
        blocks:[
            {id:'t1',type:'image',  x:0,  y:0,  w:12,h:13,fit:'contain',bg:'#f8f8f8',border:false,border_radius:0,opacity:1},
            {id:'t2',type:'text',   x:13, y:0,  w:35,h:6, field:'description',font_size:2.8,font_weight:'bold',color:'#111',align:'left',font_family:'Arial',line_clamp:2,opacity:1},
            {id:'t3',type:'text',   x:13, y:6.5,w:22,h:3, field:'manufacture_part_number',font_size:1.8,font_weight:'normal',color:'#555',align:'left',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'t4',type:'badge',  x:13, y:10, w:10,h:3.5,field:'package',bg:'#ebebeb',color:'#333',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'t5',type:'badge',  x:24, y:10, w:9, h:3.5,field:'quantity',bg:'#d0e8ff',color:'#1a5080',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'t6',type:'qr',     x:48, y:0,  w:12,h:12,show_label:true,label_size:1.1,bg:'#fff',fg:'#000'},
            {id:'t7',type:'badge',  x:0,  y:14, w:60,h:3.5,field:'location',bg:'#fff3cc',color:'#7a5a00',font_size:1.5,border_radius:1,font_weight:'600',prefix:'⌖ '},
        ]
    },
    tiroir_compact: {
        label:'Tiroir compact', group:'generic', canvas:{w:40,h:20,bg:'#ffffff'},
        blocks:[
            {id:'c1',type:'text',  x:0,y:0,   w:28,h:6,  field:'description',font_size:2.5,font_weight:'bold',color:'#111',align:'left',font_family:'Arial',line_clamp:2,opacity:1},
            {id:'c2',type:'text',  x:0,y:6.5, w:20,h:3,  field:'lcsc_part_number',font_size:1.8,font_weight:'normal',color:'#4a90d9',align:'left',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'c3',type:'badge', x:0,y:10.5,w:9, h:3.5,field:'package',bg:'#ebebeb',color:'#333',font_size:1.4,border_radius:1,font_weight:'600',prefix:''},
            {id:'c4',type:'badge', x:10,y:10.5,w:9,h:3.5,field:'quantity',bg:'#d0e8ff',color:'#1a5080',font_size:1.4,border_radius:1,font_weight:'600',prefix:''},
            {id:'c5',type:'qr',    x:29,y:0,  w:11,h:11, show_label:false,label_size:1,bg:'#fff',fg:'#000'},
            {id:'c6',type:'badge', x:0, y:15, w:40,h:3.5,field:'location',bg:'#fff3cc',color:'#7a5a00',font_size:1.4,border_radius:1,font_weight:'600',prefix:'⌖ '},
        ]
    },
    sachet: {
        label:'Sachet', group:'generic', canvas:{w:50,h:30,bg:'#ffffff'},
        blocks:[
            {id:'s1',type:'rect',  x:0,y:0,  w:50,h:10,bg:'#1e1b4b',border:false,border_radius:0,opacity:1},
            {id:'s2',type:'text',  x:1,y:1.5,w:36,h:7, field:'description',font_size:3.2,font_weight:'bold',color:'#ffffff',align:'left',font_family:'Arial',line_clamp:2,opacity:1},
            {id:'s3',type:'image', x:37,y:0, w:10,h:10,fit:'contain',bg:'#1e1b4b',border:false,border_radius:0,opacity:1},
            {id:'s4',type:'text',  x:1,y:11, w:30,h:4, field:'manufacturer',font_size:2.0,font_weight:'600',color:'#333',align:'left',font_family:'Arial',line_clamp:1,opacity:1},
            {id:'s5',type:'text',  x:1,y:15.5,w:30,h:3,field:'manufacture_part_number',font_size:1.8,font_weight:'normal',color:'#555',align:'left',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'s6',type:'badge', x:1,y:19.5,w:10,h:3.5,field:'package',bg:'#ebebeb',color:'#333',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'s7',type:'badge', x:12,y:19.5,w:10,h:3.5,field:'rohs',bg:'#d4f0dd',color:'#065f46',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'s8',type:'badge', x:23,y:19.5,w:12,h:3.5,field:'quantity',bg:'#d0e8ff',color:'#1a5080',font_size:1.5,border_radius:1,font_weight:'600',prefix:'Qté: '},
            {id:'s9',type:'qr',    x:38,y:10, w:12,h:12,show_label:true,label_size:1.1,bg:'#fff',fg:'#000'},
            {id:'s10',type:'badge',x:0, y:24, w:50,h:3.5,field:'location',bg:'#fff3cc',color:'#7a5a00',font_size:1.5,border_radius:1,font_weight:'600',prefix:'⌖ '},
        ]
    },
    minimal: {
        label:'Minimal', group:'generic', canvas:{w:40,h:15,bg:'#ffffff'},
        blocks:[
            {id:'m1',type:'text',  x:1,y:1,  w:38,h:7,field:'description',font_size:3.5,font_weight:'bold',color:'#111',align:'center',font_family:'Arial',line_clamp:2,opacity:1},
            {id:'m2',type:'text',  x:1,y:8.5,w:20,h:3,field:'manufacture_part_number',font_size:2.0,font_weight:'normal',color:'#555',align:'center',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'m3',type:'badge', x:22,y:8.5,w:10,h:3,field:'package',bg:'#ebebeb',color:'#333',font_size:1.6,border_radius:1,font_weight:'600',prefix:''},
        ]
    },
    boite: {
        label:'Grande boîte', group:'generic', canvas:{w:100,h:50,bg:'#ffffff'},
        blocks:[
            {id:'g1',type:'rect',  x:0,y:0,  w:100,h:18,bg:'#f8f8ff',border:true,border_color:'#e0e0f0',border_width:0.3,border_radius:0,opacity:1},
            {id:'g2',type:'image', x:1,y:1,  w:16,h:16,fit:'contain',bg:'#f8f8ff',border:false,border_radius:2,opacity:1},
            {id:'g3',type:'text',  x:19,y:1, w:60,h:9, field:'description',font_size:4.5,font_weight:'bold',color:'#111',align:'left',font_family:'Arial',line_clamp:2,opacity:1},
            {id:'g4',type:'text',  x:19,y:10,w:40,h:5, field:'manufacturer',font_size:3.0,font_weight:'normal',color:'#555',align:'left',font_family:'Arial',line_clamp:1,opacity:1},
            {id:'g5',type:'qr',    x:80,y:1, w:18,h:16,show_label:true,label_size:1.5,bg:'#fff',fg:'#000'},
            {id:'g6',type:'text',  x:0,y:19, w:50,h:5, field:'manufacture_part_number',font_size:2.5,font_weight:'600',color:'#333',align:'left',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'g7',type:'badge', x:0,y:25, w:18,h:5, field:'package',bg:'#ebebeb',color:'#333',font_size:2.0,border_radius:1,font_weight:'600',prefix:''},
            {id:'g8',type:'badge', x:19,y:25,w:18,h:5, field:'quantity',bg:'#d0e8ff',color:'#1a5080',font_size:2.0,border_radius:1,font_weight:'600',prefix:'Qté: '},
            {id:'g9',type:'badge', x:38,y:25,w:18,h:5, field:'rohs',bg:'#d4f0dd',color:'#065f46',font_size:2.0,border_radius:1,font_weight:'600',prefix:''},
            {id:'g10',type:'separator',x:0,y:32,w:100,h:0.5,direction:'horizontal',color:'#dde',thickness:0.4,dash:false},
            {id:'g11',type:'text', x:0,y:33, w:100,h:5, field:'location',font_size:3.0,font_weight:'bold',color:'#7a5a00',align:'center',font_family:'Arial',line_clamp:1,opacity:1},
            {id:'g12',type:'text', x:0,y:39, w:100,h:5, field:'notes',font_size:2.2,font_weight:'normal',color:'#888',align:'left',font_family:'Arial',line_clamp:2,opacity:0.8},
        ]
    },
    gf_1x1: {
        label:'Bac 1×1', group:'gridfinity', canvas:{w:41,h:12,bg:'#ffffff'},
        blocks:[
            {id:'gf11_1',type:'text',  x:0.5,y:0.5,w:27,h:6,  field:'description',font_size:2.8,font_weight:'bold',color:'#111',align:'left',font_family:'Arial',line_clamp:1,opacity:1},
            {id:'gf11_2',type:'text',  x:0.5,y:7,  w:18,h:3.5,field:'manufacture_part_number',font_size:1.8,font_weight:'normal',color:'#555',align:'left',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'gf11_3',type:'badge', x:19,y:7,   w:9, h:3.5,field:'package',bg:'#ebebeb',color:'#333',font_size:1.4,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf11_4',type:'qr',    x:29,y:0.5, w:11,h:11, show_label:false,label_size:1,bg:'#fff',fg:'#000'},
            {id:'gf11_5',type:'badge', x:0.5,y:8.5,w:13,h:3,  field:'location',bg:'#fff3cc',color:'#7a5a00',font_size:1.3,border_radius:1,font_weight:'600',prefix:'⌖'},
        ]
    },
    gf_2x1: {
        label:'Bac 2×1', group:'gridfinity', canvas:{w:83,h:12,bg:'#ffffff'},
        blocks:[
            {id:'gf21_1',type:'image', x:0.5,y:0.5,w:11,h:11,fit:'contain',bg:'#f8f8f8',border:false,border_radius:1,opacity:1},
            {id:'gf21_2',type:'text',  x:13,y:0.5, w:45,h:6,  field:'description',font_size:2.8,font_weight:'bold',color:'#111',align:'left',font_family:'Arial',line_clamp:2,opacity:1},
            {id:'gf21_3',type:'text',  x:13,y:7,   w:30,h:3.5,field:'manufacture_part_number',font_size:1.8,font_weight:'normal',color:'#555',align:'left',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'gf21_4',type:'badge', x:44,y:7,   w:12,h:3.5,field:'package',bg:'#ebebeb',color:'#333',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf21_5',type:'badge', x:57,y:7,   w:11,h:3.5,field:'quantity',bg:'#d0e8ff',color:'#1a5080',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf21_6',type:'qr',    x:71,y:0.5, w:11,h:11, show_label:false,label_size:1,bg:'#fff',fg:'#000'},
            {id:'gf21_7',type:'badge', x:13,y:8.5, w:25,h:3,  field:'location',bg:'#fff3cc',color:'#7a5a00',font_size:1.3,border_radius:1,font_weight:'600',prefix:'⌖ '},
        ]
    },
    gf_3x1: {
        label:'Bac 3×1', group:'gridfinity', canvas:{w:125,h:12,bg:'#ffffff'},
        blocks:[
            {id:'gf31_1',type:'image', x:0.5,y:0.5,w:11,h:11,fit:'contain',bg:'#f8f8f8',border:false,border_radius:1,opacity:1},
            {id:'gf31_2',type:'text',  x:13,y:0.5, w:70,h:6,  field:'description',font_size:3.0,font_weight:'bold',color:'#111',align:'left',font_family:'Arial',line_clamp:1,opacity:1},
            {id:'gf31_3',type:'text',  x:13,y:7,   w:40,h:3.5,field:'manufacture_part_number',font_size:1.8,font_weight:'normal',color:'#555',align:'left',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'gf31_4',type:'badge', x:54,y:7,   w:12,h:3.5,field:'package',bg:'#ebebeb',color:'#333',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf31_5',type:'badge', x:67,y:7,   w:11,h:3.5,field:'quantity',bg:'#d0e8ff',color:'#1a5080',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf31_6',type:'badge', x:79,y:7,   w:14,h:3.5,field:'rohs',bg:'#d4f0dd',color:'#065f46',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf31_7',type:'qr',    x:113,y:0.5,w:11,h:11, show_label:false,label_size:1,bg:'#fff',fg:'#000'},
            {id:'gf31_8',type:'badge', x:13,y:8.5, w:35,h:3,  field:'location',bg:'#fff3cc',color:'#7a5a00',font_size:1.4,border_radius:1,font_weight:'600',prefix:'⌖ '},
        ]
    },
    gf_4x1: {
        label:'Bac 4×1', group:'gridfinity', canvas:{w:167,h:12,bg:'#ffffff'},
        blocks:[
            {id:'gf41_1',type:'image', x:0.5,y:0.5,w:11,h:11,fit:'contain',bg:'#f8f8f8',border:false,border_radius:1,opacity:1},
            {id:'gf41_2',type:'text',  x:13,y:0.5, w:100,h:6, field:'description',font_size:3.2,font_weight:'bold',color:'#111',align:'left',font_family:'Arial',line_clamp:1,opacity:1},
            {id:'gf41_3',type:'text',  x:13,y:7,   w:50,h:3.5,field:'manufacture_part_number',font_size:1.9,font_weight:'normal',color:'#555',align:'left',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'gf41_4',type:'badge', x:64,y:7,   w:13,h:3.5,field:'package',bg:'#ebebeb',color:'#333',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf41_5',type:'badge', x:78,y:7,   w:12,h:3.5,field:'quantity',bg:'#d0e8ff',color:'#1a5080',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf41_6',type:'badge', x:91,y:7,   w:10,h:3.5,field:'rohs',bg:'#d4f0dd',color:'#065f46',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf41_7',type:'badge', x:102,y:7,  w:18,h:3.5,field:'unit_price',bg:'#fce7f3',color:'#831843',font_size:1.5,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf41_8',type:'qr',    x:155,y:0.5,w:11,h:11, show_label:false,label_size:1,bg:'#fff',fg:'#000'},
            {id:'gf41_9',type:'badge', x:13,y:8.5, w:45,h:3,  field:'location',bg:'#fff3cc',color:'#7a5a00',font_size:1.4,border_radius:1,font_weight:'600',prefix:'⌖ '},
        ]
    },
    gf_2x2: {
        label:'Bac 2×2', group:'gridfinity', canvas:{w:83,h:25,bg:'#ffffff'},
        blocks:[
            {id:'gf22_1',type:'rect',  x:0,y:0,    w:83,h:10,bg:'#f0f4ff',border:false,border_radius:0,opacity:1},
            {id:'gf22_2',type:'image', x:0.5,y:0.5,w:9, h:9, fit:'contain',bg:'#f0f4ff',border:false,border_radius:1,opacity:1},
            {id:'gf22_3',type:'text',  x:11,y:0.5, w:60,h:5.5,field:'description',font_size:2.8,font_weight:'bold',color:'#1e1b4b',align:'left',font_family:'Arial',line_clamp:2,opacity:1},
            {id:'gf22_4',type:'text',  x:11,y:6.5, w:45,h:3,  field:'manufacture_part_number',font_size:1.8,font_weight:'normal',color:'#444',align:'left',font_family:'Courier New',line_clamp:1,opacity:1},
            {id:'gf22_5',type:'qr',    x:71,y:0.5, w:11,h:11, show_label:false,label_size:1,bg:'#f0f4ff',fg:'#1e1b4b'},
            {id:'gf22_6',type:'separator',x:0,y:10,w:83,h:0.4,direction:'horizontal',color:'#c7d2fe',thickness:0.4,dash:false},
            {id:'gf22_7',type:'badge', x:0.5,y:11, w:13,h:4,  field:'package',bg:'#ebebeb',color:'#333',font_size:1.6,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf22_8',type:'badge', x:14.5,y:11,w:13,h:4,  field:'quantity',bg:'#d0e8ff',color:'#1a5080',font_size:1.6,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf22_9',type:'badge', x:28.5,y:11,w:10,h:4,  field:'rohs',bg:'#d4f0dd',color:'#065f46',font_size:1.6,border_radius:1,font_weight:'600',prefix:''},
            {id:'gf22_10',type:'badge',x:0.5,y:16.5,w:82,h:4, field:'location',bg:'#fff3cc',color:'#7a5a00',font_size:1.6,border_radius:1,font_weight:'600',prefix:'⌖ '},
            {id:'gf22_11',type:'text', x:0.5,y:21.5,w:82,h:3, field:'notes',font_size:1.6,font_weight:'normal',color:'#888',align:'left',font_family:'Arial',line_clamp:1,opacity:0.8},
        ]
    },
};

// Code128B

// Façades de tiroir : une seule source, partagée avec label_model.py
try {
  const r = await fetch(new URL("./facades.json", import.meta.url));
  for (const [k, t] of Object.entries(await r.json())) if (!k.startsWith("_")) TEMPLATES[k] = t;
} catch { /* hors ligne ou fichier absent : les autres modèles restent disponibles */ }

// Faces avant de bac (une étiquette par largeur) : même principe, partagé avec label_model.py
try {
  const r = await fetch(new URL("./faces.json", import.meta.url));
  for (const [k, t] of Object.entries(await r.json())) if (!k.startsWith("_")) TEMPLATES[k] = t;
} catch { /* idem */ }
