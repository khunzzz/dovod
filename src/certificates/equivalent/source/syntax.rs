//! Single-pass, bounded interpreter. No name lookup outside this file,
//! skipping unknown statements, compiler AST, bytecode or ABI metadata.
use super::*;

fn tokenize(mut text: &str) -> Result<Vec<&str>> {
    let mut tokens = Vec::new();
    while !text.is_empty() {
        let c = text.as_bytes()[0];
        if c.is_ascii_whitespace() {
            text = &text[1..];
            continue;
        }
        if text.starts_with("//") {
            text = text.split_once('\n').map_or("", |(_, rest)| rest);
            continue;
        }
        let n = if c.is_ascii_alphanumeric() || c == b'_' {
            text.bytes()
                .take_while(|b| b.is_ascii_alphanumeric() || *b == b'_')
                .count()
        } else if text.starts_with("->") || text.starts_with("..") {
            2
        } else {
            ensure!(
                b"{}()[],:;=+-*".contains(&c),
                "unsupported source character"
            );
            1
        };
        ensure!(tokens.len() < 65_536 && n <= 64, "source token limit");
        tokens.push(&text[..n]);
        text = &text[n..];
    }
    Ok(tokens)
}

struct Binding {
    boolean: bool,
    array: bool,
    mutable: bool,
    entries: Vec<Poly>,
}

struct Parser<'s, 'r> {
    tokens: Vec<&'s str>,
    pos: usize,
    bindings: BTreeMap<&'s str, Binding>,
    index: Option<(&'s str, usize)>,
    ring: &'r mut Ring,
}

impl<'s> Parser<'s, '_> {
    fn peek(&self) -> &'s str {
        self.tokens.get(self.pos).copied().unwrap_or("")
    }

    fn eat(&mut self, s: &str) -> bool {
        if self.peek() != s {
            return false;
        }
        self.pos += 1;
        true
    }

    fn take(&mut self) -> Result<&'s str> {
        let t = self.peek();
        ensure!(!t.is_empty(), "unexpected end of source");
        self.pos += 1;
        self.ring.charge(1)?;
        Ok(t)
    }

    fn expect(&mut self, s: &str) -> Result<()> {
        ensure!(
            self.eat(s),
            "expected {s} at token {}, got {:?}",
            self.pos,
            self.peek()
        );
        Ok(())
    }

    fn name(&mut self) -> Result<&'s str> {
        let t = self.take()?;
        ensure!(
            t.as_bytes()[0].is_ascii_alphabetic()
                && !matches!(
                    t,
                    "as" | "let"
                        | "mut"
                        | "if"
                        | "else"
                        | "for"
                        | "in"
                        | "fn"
                        | "main"
                        | "pub"
                        | "Field"
                        | "bool"
                        | "true"
                        | "false"
                        | "return"
                        | "assert"
                        | "unsafe"
                ),
            "expected identifier, got {t}"
        );
        Ok(t)
    }

    fn fresh_name(&mut self) -> Result<&'s str> {
        let name = self.name()?;
        ensure!(!self.bindings.contains_key(name), "repeated binding {name}");
        Ok(name)
    }

    fn number(&mut self) -> Result<u64> {
        let t = self.take()?;
        ensure!(
            t.bytes().all(|b| b.is_ascii_digit()) && (t == "0" || !t.starts_with('0')),
            "expected unsigned decimal integer"
        );
        Ok(t.parse()?)
    }

    fn length(&mut self) -> Result<usize> {
        let n = self.number()?;
        ensure!((1..=4096).contains(&n), "invalid static length");
        Ok(n as usize)
    }

    fn parameter(&mut self, r: &mut Reference) -> Result<()> {
        let name = self.fresh_name()?;
        self.expect(":")?;
        let public = self.eat("pub");
        let array = self.eat("[");
        let boolean = self.eat("bool");
        if !boolean {
            self.expect("Field")?;
        }
        let n = if array {
            self.expect(";")?;
            let n = self.length()?;
            self.expect("]")?;
            n
        } else {
            1
        };
        ensure!(r.inputs.len() + n <= 4096, "source input limit");
        let mut entries = Vec::with_capacity(n);
        for i in 0..n {
            let witness = r.inputs.len() as u32;
            r.inputs.push(Input {
                name: name.into(),
                index: array.then_some(i as u32),
                boolean,
                public,
                witness,
            });
            let p = self.ring.fresh(boolean.then_some(1));
            entries.push(p.clone());
            r.values.insert(Witness(witness), p);
        }
        self.bindings.insert(
            name,
            Binding {
                boolean,
                array,
                mutable: false,
                entries,
            },
        );
        Ok(())
    }

    fn lookup(&mut self) -> Result<(Poly, bool)> {
        let name = self.name()?;
        let array = self.eat("[");
        let i = if array {
            let i = if let Some((var, i)) = self.index
                && self.eat(var)
            {
                i
            } else {
                usize::try_from(self.number()?)?
            };
            self.expect("]")?;
            i
        } else {
            0
        };
        let b = self
            .bindings
            .get(name)
            .ok_or_else(|| eyre!("unknown name {name}"))?;
        ensure!(array == b.array, "array access mismatch for {name}");
        let p = b
            .entries
            .get(i)
            .ok_or_else(|| eyre!("out of bounds {name}[{i}]"))?;
        self.ring.charge(p.len())?;
        Ok((p.clone(), b.boolean))
    }

    fn atom(&mut self, depth: usize) -> Result<Poly> {
        if self.eat("(") {
            let p = self.expr(depth + 1)?;
            self.expect(")")?;
            return Ok(p);
        }
        if self.eat("if") {
            let (bit, boolean) = self.lookup()?;
            ensure!(boolean, "expected bool selector");
            self.expect("{")?;
            let mut yes = self.expr(depth + 1)?;
            self.expect("}")?;
            self.expect("else")?;
            self.expect("{")?;
            let mut no = self.expr(depth + 1)?;
            self.expect("}")?;
            // No side effects in either branch. b in {0,1} is supplied by
            // the reference signature and also required in the artifact.
            self.ring.sum(&mut yes, &no, -F::one())?;
            self.ring.product(&mut no, &bit, &yes, F::one())?;
            return Ok(no);
        }
        if self.peek().starts_with(|c: char| c.is_ascii_digit()) {
            let mut p = Poly::new();
            add(&mut p, vec![], F::from(self.number()?));
            return Ok(p);
        }
        let (p, boolean) = self.lookup()?;
        if boolean {
            self.expect("as")?;
            self.expect("Field")?;
        }
        Ok(p)
    }

    fn term(&mut self, depth: usize) -> Result<Poly> {
        let mut x = self.atom(depth)?;
        while self.eat("*") {
            let y = self.atom(depth)?;
            let mut out = Poly::new();
            self.ring.product(&mut out, &x, &y, F::one())?;
            x = out;
        }
        Ok(x)
    }

    fn expr(&mut self, depth: usize) -> Result<Poly> {
        ensure!(depth <= 64, "source nesting limit");
        let mut x = self.term(depth)?;
        while matches!(self.peek(), "+" | "-") {
            let k = if self.take()? == "+" {
                F::one()
            } else {
                -F::one()
            };
            let y = self.term(depth)?;
            self.ring.sum(&mut x, &y, k)?;
        }
        Ok(x)
    }

    fn local(&mut self) -> Result<()> {
        let mutable = self.eat("mut");
        let name = self.fresh_name()?;
        if self.eat(":") {
            self.expect("Field")?;
        }
        self.expect("=")?;
        let p = self.expr(0)?;
        self.expect(";")?;
        self.ring.retain(&p)?;
        let binding = Binding {
            boolean: false,
            array: false,
            mutable,
            entries: vec![p],
        };
        self.bindings.insert(name, binding);
        Ok(())
    }

    fn assign(&mut self) -> Result<()> {
        let name = self.name()?;
        self.expect("=")?;
        let p = self.expr(0)?;
        self.expect(";")?;
        let b = self
            .bindings
            .get_mut(name)
            .filter(|b| b.mutable)
            .ok_or_else(|| eyre!("expected mutable local {name}"))?;
        self.ring.retain(&p)?;
        b.entries[0] = p;
        Ok(())
    }

    fn repeat(&mut self) -> Result<()> {
        let index = if self.eat("_") {
            None
        } else {
            Some(self.fresh_name()?)
        };
        self.expect("in")?;
        self.expect("0")?;
        self.expect("..")?;
        let n = self.length()?;
        self.expect("{")?;
        let body = self.pos;
        for i in 0..n {
            self.pos = body;
            self.index = index.map(|name| (name, i));
            self.assign()?;
            while !self.eat("}") {
                self.assign()?;
            }
        }
        self.index = None;
        Ok(())
    }

    fn main(&mut self) -> Result<Reference> {
        let mut r = Reference {
            inputs: vec![],
            values: BTreeMap::new(),
            outputs: vec![],
        };
        self.expect("fn")?;
        self.expect("main")?;
        self.expect("(")?;
        if !self.eat(")") {
            self.parameter(&mut r)?;
            while self.eat(",") {
                self.parameter(&mut r)?;
            }
            self.expect(")")?;
        }
        self.expect("->")?;
        self.expect("pub")?;
        let tuple = self.eat("(");
        self.expect("Field")?;
        let mut count = 1;
        if tuple {
            while self.eat(",") {
                self.expect("Field")?;
                count += 1;
            }
            ensure!((2..=256).contains(&count), "invalid tuple size");
            self.expect(")")?;
        }
        self.expect("{")?;
        loop {
            if self.eat("let") {
                self.local()?;
            } else if self.eat("for") {
                self.repeat()?;
            } else if self.tokens.get(self.pos + 1) == Some(&"=") {
                self.assign()?;
            } else {
                break;
            }
        }
        if tuple {
            self.expect("(")?;
        }
        for i in 0..count {
            if i != 0 {
                self.expect(",")?;
            }
            let p = self.expr(0)?;
            self.ring.retain(&p)?;
            r.outputs.push(p);
        }
        if tuple {
            self.expect(")")?;
        }
        self.expect("}")?;
        ensure!(self.pos == self.tokens.len(), "unexpected trailing source");
        Ok(r)
    }
}

pub(super) fn evaluate(text: &str, ring: &mut Ring) -> Result<Reference> {
    Parser {
        tokens: tokenize(text)?,
        pos: 0,
        index: None,
        bindings: BTreeMap::new(),
        ring,
    }
    .main()
}
