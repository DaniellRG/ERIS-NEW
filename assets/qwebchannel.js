"use strict";
var QWebChannel = (function() {
    function QWebChannel(transport, initCallback) {
        if (typeof transport !== "object" || typeof transport.send !== "function") {
            console.error("QWebChannel: bad transport");
            return;
        }
        var channel = this;
        this.transport = transport;
        this.send = function(data) {
            if (typeof data !== "string") data = JSON.stringify(data);
            transport.send(data);
        };
        this.objects = {};
        this._id_ctr = 0;
        this._callbacks = {};
        this._objectMap = {};
        transport.onmessage = function(message) {
            var data = message.data;
            if (typeof data === "string") try { data = JSON.parse(data); } catch(e) { return; }
            channel._handleMessage(data);
        };
        this.send({type: 0}); // TYPE_INIT
        this._initCallback = initCallback;
    }
    QWebChannel.prototype._handleMessage = function(data) {
        var channel = this;
        if (data.type === 1) { // TYPE_IDLE
        } else if (data.type === 6) { // TYPE_INIT
            var objs = data.data;
            for (var name in objs) {
                channel._buildObject(name, objs[name]);
            }
            if (channel._initCallback) channel._initCallback(channel);
        } else if (data.type === 7) { // TYPE_DEBUG
        } else if (data.type === 3) { // TYPE_SIGNAL
            var obj = channel.objects[data.object];
            if (obj) {
                var sig = obj._signals[data.signal];
                if (sig && sig.callbacks) {
                    sig.callbacks.forEach(function(cb){ try{cb.apply(obj, data.args||[]);}catch(e){} });
                }
            }
        } else if (data.type === 2) { // TYPE_RESPONSE
            var cb = channel._callbacks[data.id];
            if (cb) { delete channel._callbacks[data.id]; cb(data.data); }
        }
    };
    QWebChannel.prototype._buildObject = function(name, info) {
        var channel = this;
        var obj = { _signals: {}, _id: name };
        // Build methods
        (info.methods||[]).forEach(function(meth) {
            var mname = meth[0], mid = meth[1];
            obj[mname] = function() {
                var args = Array.prototype.slice.call(arguments);
                var cb = null;
                if (args.length && typeof args[args.length-1] === "function") cb = args.pop();
                var id = ++channel._id_ctr;
                if (cb) channel._callbacks[id] = cb;
                channel.send({type: 5, object: name, method: mid, args: args, id: id});
            };
        });
        // Build properties
        (info.properties||[]).forEach(function(prop) {
            var pname = prop[0];
            obj[pname] = prop[3];
        });
        // Build signals
        (info.signals||[]).forEach(function(sig) {
            var sname = sig[0], sid = sig[1];
            obj._signals[sname] = { id: sid, callbacks: [] };
            obj[sname] = { connect: function(cb){ obj._signals[sname].callbacks.push(cb); } };
        });
        channel.objects[name] = obj;
        channel._objectMap[name] = info;
    };
    return QWebChannel;
})();