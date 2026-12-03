"""Explicit nonessential plug price policy. No discovery enrollment.

A configured power sensor can report standby. ``standby_off: true`` may switch
that plug off. Otherwise the reading never switches the plug.

A finite reading of at most 4000 W on the tick that turns a plug off starts a
process-local savings estimate. Later ticks add that power times the import
price. The estimate never switches a plug.
"""
from datetime import datetime
import math
import re


def finite(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def watts(snapshot):
    """Power sensor state in watts. kW is converted. Other units and words are unknown."""
    if not isinstance(snapshot,dict):return None
    raw=snapshot.get('state')
    if isinstance(raw,bool):return None
    try:value=float(raw)
    except (TypeError,ValueError):return None
    if not math.isfinite(value) or value<0:return None
    attributes=snapshot.get('attributes')
    unit=str(attributes.get('unit_of_measurement') or 'W').strip() if isinstance(attributes,dict) else 'W'
    if unit=='W':return value
    if unit=='kW':return value*1000
    return None


def policy_price(spot,strategy,at,transform):
    if not finite(spot) or not isinstance(strategy,dict) or strategy.get('price_fallback') is not False:return None
    price=transform(spot,at)
    return price if finite(price) else None


class Controller:
    def __init__(self,config):
        self.devices=[];self.state={};self.standby={};self.saved={}
        if not isinstance(config,dict) or config.get('enabled') is not True:return
        devices=config.get('devices',[])
        if not isinstance(devices,list) or len(devices)>32:raise ValueError('At most 32 smart plugs supported')
        seen=set()
        for item in devices:
            if not isinstance(item,dict):raise ValueError('Invalid smart plug entry')
            if item.get('enabled') is not True or item.get('nonessential') is not True or item.get('always_on',False) is not False:continue
            entity=item.get('switch','')
            high=item.get('off_above');low=item.get('restore_below')
            on=item.get('min_on_minutes',15);off=item.get('min_off_minutes',15)
            if (not isinstance(entity,str) or not re.fullmatch(r'switch\.[a-z0-9_]+',entity)
                    or entity in seen or not all(finite(v) for v in (high,low,on,off))
                    or low>=high or not 5<=on<=1440 or not 5<=off<=1440):
                raise ValueError('Invalid smart plug thresholds, dwell or switch')
            standby_off=item.get('standby_off',False)
            if standby_off is not True and standby_off is not False:
                raise ValueError('Invalid smart plug power sensor or standby limits')
            sensor=item.get('power')
            standby_w=item.get('standby_below_w',5);standby_m=item.get('standby_minutes',30)
            if sensor is not None or 'standby_below_w' in item or 'standby_minutes' in item or standby_off is True:
                if (not isinstance(sensor,str) or not re.fullmatch(r'sensor\.[a-z0-9_]+',sensor)
                        or not finite(standby_w) or not finite(standby_m)
                        or not 0<standby_w<=100 or not 5<=standby_m<=1440):
                    raise ValueError('Invalid smart plug power sensor or standby limits')
            else:
                sensor=None
            seen.add(entity)
            self.devices.append(dict(entity=entity,high=high,low=low,on_s=on*60,off_s=off*60,
                                     power=sensor,standby_w=standby_w,standby_s=standby_m*60,
                                     standby_off=standby_off))

    @staticmethod
    def identity(snapshot):
        if not isinstance(snapshot,dict) or snapshot.get('state') not in ('on','off'):return None
        context=snapshot.get('context')
        if not isinstance(context,dict):return None
        context=context.get('id')
        changed=snapshot.get('last_changed')
        if not isinstance(context,str) or not context or not isinstance(changed,str):return None
        try:
            dt=datetime.fromisoformat(changed)
            if dt.utcoffset() is None:return None
        except ValueError:return None
        return snapshot['state'],context,changed

    def _note_standby(self,now,read,power,record):
        """Report an on plug that stays at or below its watt limit. Never writes."""
        if power is None or not finite(now):return
        for device in self.devices:
            sensor=device.get('power')
            if not sensor:continue
            entity=device['entity']
            try:
                identity=self.identity(read(entity))
                reading=power(sensor)
            except Exception:
                identity,reading=None,None
            if identity and identity[0]=='on' and finite(reading):
                self._watts_now[entity]=reading
            low=bool(identity and identity[0]=='on' and finite(reading) and reading<=device['standby_w'])
            prev=self.standby.get(entity)
            if not low:
                self.standby.pop(entity,None)
                continue
            since=prev['since'] if prev and now>=prev['since'] else now
            noted=bool(prev and prev.get('noted') and prev['since']==since)
            if not noted and now-since>=device['standby_s'] and record:
                try:record(entity,f'standby about {reading:.0f} W')
                except Exception:noted=False
                else:noted=True
            self.standby[entity]={'since':since,'noted':noted}

    def _stop_savings(self,entity):
        row=self.saved.get(entity)
        if row:row['open']=False

    def _skip_savings_span(self,now):
        """A missing price covers this span. Do not price it as zero or as the next price."""
        if not finite(now):return
        for row in self.saved.values():
            if row.get('open') and now>=row.get('accounted',now):
                row['accounted']=now

    def _accrue(self,entity,now,price):
        row=self.saved.get(entity)
        if not row or not row.get('open') or not finite(now) or not finite(price):return
        gap=now-row['accounted']
        if gap<=0:return
        row['accounted']=now
        if gap>900:return
        wh=row['watts']*gap/3600
        row['wh']+=wh
        row['cost']+=wh/1000*price

    def _start_savings(self,entity,now):
        """The watts just read while the plug was still on. Above 4000 W is not an estimate."""
        reading=self._watts_now.get(entity)
        if not finite(reading) or reading>4000:return
        prev=self.saved.get(entity) or {}
        self.saved[entity]={'wh':float(prev.get('wh') or 0),'cost':float(prev.get('cost') or 0),
                            'watts':reading,'open':True,'accounted':now}

    def tick(self,price,now,read,write,shadow=False,cut=(),power=None,record=None):
        """read is a fresh HA GET; write returns the changed state, never an ACK.

        Missing evidence, manual changes and ambiguous writes suspend that device
        until restart. Ownership is never restored from disk or inferred from off.
        ``cut`` names plugs presence wants off. A missing price never writes.
        Standby is a log line unless standby_off is set. Shadow mode never writes.
        A plug switched off for standby stays off when the price falls. A presence off
        is switched back on once presence no longer wants it off and the price is not high.
        Savings count only after a confirmed off, and only from the power read on that tick.
        """
        self._watts_now={}
        self._note_standby(now,read,power,record)
        if shadow:
            for entity in list(self.saved):
                self._stop_savings(entity)
            self.state.clear()
            return
        if not finite(price) or not finite(now):
            self._skip_savings_span(now)
            return
        cutting=set(cut)
        for device in self.devices:
            entity=device['entity']
            previous=self.state.get(entity)
            if previous and previous.get('paused'):
                self._stop_savings(entity)
                continue
            try:identity=self.identity(read(entity))
            except Exception:identity=None
            if identity and datetime.fromisoformat(identity[2]).timestamp()>now+5:identity=None
            if identity is None:
                if previous:
                    self.state[entity]={'paused':True}
                    self._stop_savings(entity)
                continue
            if previous is None:
                self.state[entity]={'identity':identity,'since':now,'owned':False}
                continue
            if identity!=previous['identity'] or now<previous['since']:
                self.state[entity]={'paused':True}
                self._stop_savings(entity)
                continue
            if previous.get('owned') and identity[0]=='off':
                self._accrue(entity,now,price)
            turn_on=None
            reason=None
            if identity[0]=='on' and entity in cutting and now-previous['since']>=device['on_s']:
                turn_on=False
                reason='presence'
            elif identity[0]=='on' and price>device['high'] and now-previous['since']>=device['on_s']:
                turn_on=False
                reason='price'
            held=self.standby.get(entity)
            if (reason!='presence' and device.get('standby_off') and identity[0]=='on' and held and now>=held['since']
                    and now-held['since']>=device['standby_s'] and now-previous['since']>=device['on_s']):
                turn_on=False
                reason='standby'
            elif (turn_on is None and identity[0]=='off' and previous.get('owned') and previous.get('reason')=='presence'
                  and entity not in cutting and price<=device['high']
                  and now-previous['since']>=device['off_s']):
                turn_on=True
            elif (turn_on is None and identity[0]=='off' and previous.get('owned')
                  and previous.get('reason') not in ('standby','presence') and entity not in cutting
                  and price<device['low']
                  and now-previous['since']>=device['off_s']):
                turn_on=True
            if turn_on is None:continue
            # A failed/ambiguous transport may have changed the relay. Do not
            # retry it or infer restoration authority from the next observation.
            self.state[entity]={'paused':True}
            self._stop_savings(entity)
            try:changed=self.identity(write(entity,turn_on))
            except Exception:continue
            expected='on' if turn_on else 'off'
            if changed and changed[0]==expected and changed[1]!=identity[1]:
                nxt={'identity':changed,'since':now,'owned':not turn_on}
                if reason and not turn_on:nxt['reason']=reason
                self.state[entity]=nxt
                if not turn_on:self._start_savings(entity,now)


def run(controller,price,now,cut=()):
    """Isolated opt-in adapter; shares the existing HA TLS/auth/shadow safeguards."""
    if not controller.devices:return
    import homeassistant as ha
    import shadow
    def read(entity):
        response=ha.requests.get(f'{ha._BASE}/states/{entity}',headers=ha._HEADERS,timeout=5,verify=ha._VERIFY)
        response.raise_for_status()
        snapshot=response.json()
        return snapshot if isinstance(snapshot,dict) and snapshot.get('entity_id')==entity else None
    def write(entity,on):
        response=ha.requests.post(f"{ha._BASE}/services/switch/turn_{'on' if on else 'off'}",
            headers=ha._HEADERS,json={'entity_id':entity},timeout=5,verify=ha._VERIFY)
        response.raise_for_status()
        changed=response.json()
        if not isinstance(changed,list):return None
        return next((s for s in changed if isinstance(s,dict) and s.get('entity_id')==entity),None)
    def read_power(entity):
        response=ha.requests.get(f'{ha._BASE}/states/{entity}',headers=ha._HEADERS,timeout=5,verify=ha._VERIFY)
        response.raise_for_status()
        snapshot=response.json()
        return watts(snapshot) if isinstance(snapshot,dict) and snapshot.get('entity_id')==entity else None
    def record(entity,detail):
        print(f'Smart plug {entity}: {detail}')
    powered=any(device.get('power') for device in controller.devices)
    before={entity:dict(state) for entity,state in controller.state.items()}
    before_saved={entity:row.get('open') for entity,row in controller.saved.items()}
    controller.tick(price,now,read,write,shadow=shadow.active(),cut=cut,
                    power=read_power if powered else None,record=record if powered else None)
    for entity,row in controller.saved.items():
        if row.get('open') and not before_saved.get(entity):
            print(f"Smart plug {entity}: savings estimate started at {row['watts']:.0f} W")
        elif before_saved.get(entity) and not row.get('open') and (row.get('wh') or row.get('cost')):
            print(f"Smart plug {entity}: savings estimate {row['wh']:.1f} Wh, {row['cost']:.2f}")
    for entity,state in controller.state.items():
        if state.get('paused') and not before.get(entity,{}).get('paused'):
            print(f'Smart plug {entity}: suspended until restart; state or command ownership is uncertain')
        elif state.get('identity')!=before.get(entity,{}).get('identity'):
            observed=state.get('identity',('unknown',))[0]
            why=f" for {state['reason']}" if state.get('reason') else ''
            print(f"Smart plug {entity}: observed {observed}{why}")
